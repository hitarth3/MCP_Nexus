import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.agents.service import agent_orchestration_service
from app.core.exceptions import AppError
from app.core.logging import correlation_id_ctx
from app.core.security import encrypt_secret, mask_secret_preview
from app.db.base import delete_doc, find_many, find_one, insert_doc, save_doc, update_fields
from app.db.session import MongoDatabase, get_db
from app.models.identity import ApiClient, Membership, Role, User
from app.models.mcp import McpServer, ServerCredential
from app.models.orchestration import (
    AgentRun,
    ApplicationSetting,
    Conversation,
    Message,
    ModelProviderConfig,
    Notification,
)
from app.models.workflow import Workflow, WorkflowVersion
from app.repositories.workspace_repo import WorkspaceRepository
from app.schemas.auth import ApiClientOut
from app.schemas.orchestration import (
    AgentRunOut,
    AssistantMessageRequest,
    ConversationOut,
    CredentialCreate,
    CredentialOut,
    ModelProviderCreate,
    ModelProviderOut,
    NotificationOut,
    SettingsPayloadOut,
    WorkflowOut,
    WorkflowRunOut,
    WorkflowRunRequest,
    WorkflowSaveRequest,
    WorkflowValidateOut,
    WorkflowValidateRequest,
)
from app.security.rbac import Principal, require_permission
from app.services.mappers import map_workflow, map_workflow_run
from app.workflows.engine import workflow_engine
from app.workflows.examples import build_example_workflows
from app.workflows.validator import validate_workflow_graph

router = APIRouter(tags=["Orchestration & Settings"])


@router.get("/workflows")
async def list_workflows(
    principal: Annotated[Principal, Depends(require_permission("workflows:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, list]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    wfs, runs = await repo.list_workflows()
    return {
        "workflows": [map_workflow(w).model_dump(mode="json") for w in wfs],
        "runs": [map_workflow_run(r, steps).model_dump(mode="json") for r, steps in runs],
    }


@router.post("/workflows", response_model=WorkflowOut)
async def save_workflow(
    payload: WorkflowSaveRequest,
    principal: Annotated[Principal, Depends(require_permission("workflows:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> WorkflowOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    if payload.nodes:
        validation = validate_workflow_graph(payload.nodes, payload.edges)
        if not validation.valid:
            raise AppError("WORKFLOW_VALIDATION_FAILED", "; ".join(validation.errors), status_code=422)

    wf: Workflow | None = None
    if payload.id:
        try:
            wf_uuid = uuid.UUID(payload.id)
            wf = await find_one(db, Workflow, {"id": wf_uuid, "workspace_id": ws_uuid})
        except ValueError:
            wf = None

    if wf is None:
        wf = Workflow(
            workspace_id=ws_uuid,
            name=payload.name,
            description=payload.description,
            status=payload.status,
            current_version=payload.version,
            updated_by=principal.name,
            nodes_json=payload.nodes,
            edges_json=payload.edges,
        )
        await insert_doc(db, wf)
        await insert_doc(
            db,
            WorkflowVersion(
                workflow_id=wf.id,
                version=wf.current_version,
                nodes_json=payload.nodes,
                edges_json=payload.edges,
                created_by=principal.name,
            ),
        )
    else:
        version_changed = payload.version != wf.current_version
        wf.name = payload.name
        wf.description = payload.description
        wf.status = payload.status
        wf.current_version = payload.version
        wf.updated_by = principal.name
        wf.nodes_json = payload.nodes
        wf.edges_json = payload.edges
        await save_doc(db, wf)
        if version_changed:
            existing_ver = await find_one(
                db, WorkflowVersion, {"workflow_id": wf.id, "version": payload.version}
            )
            if existing_ver is None:
                await insert_doc(
                    db,
                    WorkflowVersion(
                        workflow_id=wf.id,
                        version=payload.version,
                        nodes_json=payload.nodes,
                        edges_json=payload.edges,
                        created_by=principal.name,
                    ),
                )

    return map_workflow(wf)


@router.post("/workflows/validate", response_model=WorkflowValidateOut)
async def validate_workflow(
    payload: WorkflowValidateRequest,
    _: Annotated[Principal, Depends(require_permission("workflows:read"))],
) -> WorkflowValidateOut:
    res = validate_workflow_graph(payload.nodes, payload.edges)
    return WorkflowValidateOut(valid=res.valid, errors=res.errors, warnings=res.warnings, levels=res.levels)


@router.get("/workflows/examples")
async def get_workflow_examples(
    _: Annotated[Principal, Depends(require_permission("workflows:read"))],
) -> list[dict]:
    return build_example_workflows()


@router.post("/workflows/{workflow_id}/run", response_model=WorkflowRunOut)
async def run_workflow(
    workflow_id: str,
    principal: Annotated[Principal, Depends(require_permission("workflows:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    payload: WorkflowRunRequest | None = None,
) -> WorkflowRunOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    wf = await find_one(db, Workflow, {"id": uuid.UUID(workflow_id), "workspace_id": ws_uuid})
    if wf is None:
        raise AppError("WORKFLOW_NOT_FOUND", "Workflow not found", status_code=404)

    wf_run = await workflow_engine.execute_workflow(
        db,
        principal,
        wf,
        trigger_input=payload.triggerInput if payload else {},
        max_concurrency=payload.maxConcurrency if payload else None,
    )
    repo = WorkspaceRepository(db, ws_uuid)
    _, runs = await repo.list_workflows()
    matched = next((steps for r, steps in runs if r.id == wf_run.id), [])
    return map_workflow_run(wf_run, matched)


@router.post("/workflows/runs/{run_id}/cancel", response_model=WorkflowRunOut)
async def cancel_workflow_run(
    run_id: str,
    principal: Annotated[Principal, Depends(require_permission("workflows:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> WorkflowRunOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    wf_run = await workflow_engine.cancel_run(db, principal, run_id)
    repo = WorkspaceRepository(db, ws_uuid)
    _, runs = await repo.list_workflows()
    matched = next((steps for r, steps in runs if r.id == wf_run.id), [])
    return map_workflow_run(wf_run, matched)


@router.get("/assistant/conversations", response_model=list[ConversationOut])
async def list_conversations(
    principal: Annotated[Principal, Depends(require_permission("tools:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[ConversationOut]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    convs = await find_many(db, Conversation, {"workspace_id": ws_uuid}, sort=[("updated_at", -1)])
    results: list[ConversationOut] = []
    for c in convs:
        msgs = await find_many(db, Message, {"conversation_id": c.id}, sort=[("created_at", 1)])
        results.append(
            ConversationOut(
                id=str(c.id),
                title=c.title,
                updatedAt=c.updated_at,
                mode=c.mode,
                selectedServerIds=list(c.selected_server_ids or []),
                messages=[
                    {
                        "id": str(m.id),
                        "role": m.role,
                        "content": m.content,
                        "timestamp": m.created_at.isoformat(),
                        **(m.metadata_json or {}),
                    }
                    for m in msgs
                ],
            )
        )
    return results


@router.post("/assistant/message", response_model=ConversationOut)
async def send_assistant_message(
    payload: AssistantMessageRequest,
    principal: Annotated[Principal, Depends(require_permission("tools:execute_read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ConversationOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    conv: Conversation | None = None
    if payload.conversationId:
        try:
            conv = await find_one(
                db, Conversation, {"id": uuid.UUID(payload.conversationId), "workspace_id": ws_uuid}
            )
        except ValueError:
            conv = None

    if conv is None:
        conv = Conversation(
            workspace_id=ws_uuid,
            user_id=uuid.UUID(principal.user_id) if principal.auth_type != "api_client" else None,
            title=payload.prompt[:60],
            mode=payload.mode,
            selected_server_ids=payload.selectedServerIds,
        )
        await insert_doc(db, conv)
    else:
        conv.mode = payload.mode
        conv.selected_server_ids = payload.selectedServerIds
        await save_doc(db, conv)

    await insert_doc(db, Message(conversation_id=conv.id, role="user", content=payload.prompt, metadata_json={}))

    await agent_orchestration_service.run_conversation_task(
        db,
        principal,
        conv,
        payload.prompt,
        provider_name=payload.providerId,
    )

    msgs = await find_many(db, Message, {"conversation_id": conv.id}, sort=[("created_at", 1)])
    return ConversationOut(
        id=str(conv.id),
        title=conv.title,
        updatedAt=conv.updated_at,
        mode=conv.mode,
        selectedServerIds=list(conv.selected_server_ids or []),
        messages=[
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "timestamp": m.created_at.isoformat(),
                **(m.metadata_json or {}),
            }
            for m in msgs
        ],
    )


@router.get("/assistant/runs", response_model=list[AgentRunOut])
async def list_agent_runs(
    principal: Annotated[Principal, Depends(require_permission("tools:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[AgentRunOut]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    rows = await find_many(db, AgentRun, {"workspace_id": ws_uuid}, sort=[("created_at", -1)], limit=30)
    return [
        AgentRunOut(
            id=str(r.id),
            conversationId=str(r.conversation_id),
            status=r.status,
            taskPrompt=r.task_prompt,
            modelProvider=r.model_provider,
            stages=list(r.stages_json or []),
            retrievalTrace=list(r.retrieval_trace or []),
            plan=dict(r.plan_json or {}),
            pendingApprovalId=str(r.pending_approval_id) if r.pending_approval_id else None,
            tokenUsage=r.token_usage,
            latencyMs=r.latency_ms,
            correlationId=r.correlation_id,
            createdAt=r.created_at,
        )
        for r in rows
    ]


@router.get("/notifications", response_model=list[NotificationOut])
async def list_notifications(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[NotificationOut]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    rows = await find_many(db, Notification, {"workspace_id": ws_uuid}, sort=[("created_at", -1)], limit=30)
    return [
        NotificationOut(
            id=str(n.id),
            title=n.title,
            message=n.message,
            severity=n.severity,
            timestamp=n.created_at,
            read=n.read,
            link=n.link,
        )
        for n in rows
    ]


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, bool]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    await update_fields(db, Notification, {"workspace_id": ws_uuid, "read": False}, {"read": True})
    return {"ok": True}


@router.get("/credentials", response_model=list[CredentialOut])
async def list_credentials(
    principal: Annotated[Principal, Depends(require_permission("settings:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[CredentialOut]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    creds = await find_many(db, ServerCredential, {"workspace_id": ws_uuid})
    servers = {s.id: s.name for s in await find_many(db, McpServer, {"workspace_id": ws_uuid})}
    return [
        CredentialOut(
            id=str(c.id),
            ref=c.reference_uri,
            label=c.label,
            type=c.credential_type,
            maskedPreview=c.masked_preview,
            boundServers=[servers[c.server_id]] if c.server_id and c.server_id in servers else [],
            rotatedAt=c.rotated_at.isoformat() if c.rotated_at else "N/A",
        )
        for c in creds
    ]


@router.post("/credentials", response_model=CredentialOut, status_code=status.HTTP_201_CREATED)
async def create_credential(
    payload: CredentialCreate,
    principal: Annotated[Principal, Depends(require_permission("settings:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> CredentialOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv_uuid = uuid.UUID(payload.serverId) if payload.serverId else None
    cred = ServerCredential(
        workspace_id=ws_uuid,
        server_id=srv_uuid,
        reference_uri=payload.referenceUri,
        label=payload.label,
        credential_type=payload.credentialType,
        encrypted_secret=encrypt_secret(payload.secretValue),
        masked_preview=mask_secret_preview(payload.secretValue),
        rotated_at=datetime.now(UTC),
    )
    await insert_doc(db, cred)
    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="credential.created",
        resource_type="credential",
        resource_name=payload.referenceUri,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
        details={"credentialType": payload.credentialType},
    )
    return CredentialOut(
        id=str(cred.id),
        ref=cred.reference_uri,
        label=cred.label,
        type=cred.credential_type,
        maskedPreview=cred.masked_preview,
        boundServers=[],
        rotatedAt=cred.rotated_at.isoformat() if cred.rotated_at else "now",
    )


def _map_provider(p: ModelProviderConfig) -> ModelProviderOut:
    return ModelProviderOut(
        id=str(p.id),
        name=p.name,
        provider=p.provider_type,
        providerType=p.provider_type,
        baseUrl=p.base_url,
        modelId=p.default_model,
        status="configured" if p.enabled else "disabled",
        hasApiKey=bool(p.encrypted_api_key),
        apiKeyPreview=p.api_key_preview,
        defaultForAssistant=p.is_default,
        enabled=p.enabled,
        timeoutSeconds=p.timeout_seconds,
    )


@router.get("/settings/model-providers", response_model=list[ModelProviderOut])
async def list_model_providers(
    principal: Annotated[Principal, Depends(require_permission("settings:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[ModelProviderOut]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    rows = await find_many(
        db,
        ModelProviderConfig,
        {"workspace_id": ws_uuid},
        sort=[("is_default", -1), ("name", 1)],
    )
    return [_map_provider(r) for r in rows]


@router.post("/settings/model-providers", response_model=ModelProviderOut, status_code=status.HTTP_201_CREATED)
async def upsert_model_provider(
    payload: ModelProviderCreate,
    principal: Annotated[Principal, Depends(require_permission("settings:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ModelProviderOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    if payload.isDefault:
        await update_fields(db, ModelProviderConfig, {"workspace_id": ws_uuid}, {"is_default": False})

    provider_row = await find_one(
        db, ModelProviderConfig, {"workspace_id": ws_uuid, "name": payload.name}
    )
    if provider_row is None:
        provider_row = ModelProviderConfig(
            workspace_id=ws_uuid,
            name=payload.name,
            provider_type=payload.providerType,
            base_url=payload.baseUrl,
            default_model=payload.defaultModel,
            encrypted_api_key=encrypt_secret(payload.apiKey) if payload.apiKey else None,
            api_key_preview=mask_secret_preview(payload.apiKey) if payload.apiKey else None,
            enabled=payload.enabled,
            is_default=payload.isDefault,
            timeout_seconds=payload.timeoutSeconds,
            updated_by=principal.name,
        )
        await insert_doc(db, provider_row)
    else:
        provider_row.provider_type = payload.providerType
        provider_row.base_url = payload.baseUrl
        provider_row.default_model = payload.defaultModel
        if payload.apiKey:
            provider_row.encrypted_api_key = encrypt_secret(payload.apiKey)
            provider_row.api_key_preview = mask_secret_preview(payload.apiKey)
        provider_row.enabled = payload.enabled
        provider_row.is_default = payload.isDefault
        provider_row.timeout_seconds = payload.timeoutSeconds
        provider_row.updated_by = principal.name
        await save_doc(db, provider_row)

    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="settings.model_provider_updated",
        resource_type="settings",
        resource_name=payload.name,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
        details={"providerType": payload.providerType, "model": payload.defaultModel},
    )
    return _map_provider(provider_row)


@router.delete("/settings/model-providers/{provider_id}")
async def delete_model_provider(
    provider_id: str,
    principal: Annotated[Principal, Depends(require_permission("settings:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, bool]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    row = await find_one(
        db, ModelProviderConfig, {"id": uuid.UUID(provider_id), "workspace_id": ws_uuid}
    )
    if row is None:
        raise AppError("PROVIDER_NOT_FOUND", "Model provider configuration not found", status_code=404)
    provider_name = row.name
    await delete_doc(db, ModelProviderConfig, row.id)
    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="settings.model_provider_deleted",
        resource_type="settings",
        resource_name=provider_name,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
    )
    return {"deleted": True}


@router.get("/settings", response_model=SettingsPayloadOut)
async def get_settings_overview(
    principal: Annotated[Principal, Depends(require_permission("settings:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> SettingsPayloadOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    memberships = await find_many(db, Membership, {"workspace_id": ws_uuid})
    user_ids = [str(m.user_id) for m in memberships]
    role_ids = [str(m.role_id) for m in memberships]
    users_by_id = {u.id: u for u in await find_many(db, User, {"id": {"$in": user_ids}})} if user_ids else {}
    roles_by_id = {r.id: r for r in await find_many(db, Role, {"id": {"$in": role_ids}})} if role_ids else {}

    clients = await find_many(db, ApiClient, {"workspace_id": ws_uuid})
    creds = await list_credentials(principal, db)
    providers = await list_model_providers(principal, db)
    app_setting = await find_one(
        db,
        ApplicationSetting,
        {"workspace_id": ws_uuid, "setting_key": "workspace_defaults"},
    )

    team_members = []
    for m in memberships:
        u = users_by_id.get(m.user_id)
        r = roles_by_id.get(m.role_id)
        if u is None or r is None:
            continue
        team_members.append(
            {
                "id": str(u.id),
                "name": u.name,
                "email": u.email,
                "role": r.name,
                "status": "active" if u.is_active else "invited",
                "mfaEnabled": u.mfa_enabled,
                "lastActive": "recent",
            }
        )

    return SettingsPayloadOut(
        teamMembers=team_members,
        modelProviders=[p.model_dump(mode="json") for p in providers],
        apiClients=[
            ApiClientOut(
                id=str(c.id),
                name=c.name,
                clientId=c.client_id,
                scopes=list(c.scopes),
                roleName=c.role_name,  # type: ignore[arg-type]
                lastUsed=c.last_used_at.isoformat() if c.last_used_at else "Never",
                status=c.status,
            )
            for c in clients
        ],
        credentials=creds,
        workspaceSettings=app_setting.setting_value if app_setting else {},
    )
