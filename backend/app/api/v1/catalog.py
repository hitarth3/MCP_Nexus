import time
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from mcp import types
from mcp.shared.exceptions import McpError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import redact_sensitive
from app.db.base import find_many, find_one, insert_doc, save_doc
from app.db.session import MongoDatabase, get_db
from app.mcp.client_manager import mcp_client_manager
from app.mcp.registry import list_registry_templates
from app.mcp.transports import open_mcp_session
from app.models.mcp import McpPrompt, McpResource, McpServer, ProtocolMessage
from app.rag.retriever import RetrievalMode, tool_retriever
from app.repositories.workspace_repo import WorkspaceRepository
from app.schemas.governance import ToolExecuteRequest, ToolExecuteResponse
from app.schemas.mcp import (
    InspectorSendRequest,
    PromptOut,
    PromptRenderRequest,
    ProtocolMessageOut,
    RegistryTemplateOut,
    ResourceOut,
    SemanticSearchOut,
    SemanticToolHitOut,
    ToolOut,
)
from app.security.rbac import Principal, require_permission
from app.services.execution_service import ExecutionLifecycleService
from app.services.mappers import (
    map_approval,
    map_execution,
    map_prompt,
    map_protocol_message,
    map_resource,
    map_resource_template,
    map_tool,
)

router = APIRouter(tags=["MCP Catalog & Inspector"])


def _principal_user_uuid(principal: Principal) -> uuid.UUID | None:
    try:
        return uuid.UUID(principal.user_id)
    except ValueError:
        return None


def _safe_metadata_envelope(method: str, params: dict[str, Any], diagnostic_mode: bool) -> dict[str, Any]:
    if diagnostic_mode:
        return {"method": method, "params": redact_sensitive(params)}
    return {
        "method": method,
        "paramKeys": sorted(params.keys()),
        "loggingMode": "metadata_only",
    }


@router.get("/registry", response_model=list[RegistryTemplateOut])
async def list_registry_templates_endpoint(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    search: str | None = None,
    category: str | None = None,
    transport: str | None = None,
) -> list[RegistryTemplateOut]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    servers = await find_many(db, McpServer, {"workspace_id": ws_uuid})
    namespaces = {s.namespace for s in servers}
    templates = list_registry_templates(namespaces)
    filtered = templates
    if search:
        q = search.lower()
        filtered = [t for t in filtered if q in t["name"].lower() or q in t["description"].lower()]
    if category and category != "all":
        filtered = [t for t in filtered if t["category"] == category]
    if transport and transport != "all":
        filtered = [t for t in filtered if transport in t["supportedTransports"]]
    return [RegistryTemplateOut(**t) for t in filtered]


@router.get("/tools", response_model=list[ToolOut])
async def list_tools(
    principal: Annotated[Principal, Depends(require_permission("tools:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    search: str | None = None,
    serverId: str | None = None,
    riskLevel: str | None = None,
    operationType: str | None = None,
    sortBy: str = "calls",
) -> list[ToolOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    srv_uuid = uuid.UUID(serverId) if (serverId and serverId != "all") else None
    rows = await repo.list_tools(
        search=search, server_id=srv_uuid, risk_level=riskLevel, operation_type=operationType, sort_by=sortBy
    )
    return [map_tool(t, s, sv) for t, s, sv in rows]


@router.get("/tools/semantic-search", response_model=SemanticSearchOut)
async def semantic_search_tools(
    principal: Annotated[Principal, Depends(require_permission("tools:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    query: str = "",
    mode: RetrievalMode = "hybrid",
    topK: int = 10,
    serverId: str | None = None,
    riskLevel: str | None = None,
    operationType: str | None = None,
) -> SemanticSearchOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    repo = WorkspaceRepository(db, ws_uuid)
    rows = await repo.list_tools(sort_by="calls")
    by_id = {str(t.id): (t, s, sv) for t, s, sv in rows}

    hits, meta = await tool_retriever.search(
        db,
        principal,
        query,
        top_k=max(1, min(topK, 50)),
        mode=mode,
        server_ids=[serverId] if (serverId and serverId != "all") else None,
        risk_levels=[riskLevel] if (riskLevel and riskLevel != "all") else None,
        operation_types=[operationType] if (operationType and operationType != "all") else None,
        include_disabled=True,
        enforce_executable_auth=False,
    )
    out_hits: list[SemanticToolHitOut] = []
    for h in hits:
        triple = by_id.get(h.tool_id)
        if triple is None:
            continue
        t, s, sv = triple
        out_hits.append(
            SemanticToolHitOut(
                tool=map_tool(t, s, sv),
                score=h.score,
                semanticScore=h.semantic_score,
                lexicalScore=h.lexical_score,
                policyEffect=h.policy_effect,
                policyReason=h.policy_reason,
                matchedTerms=h.matched_terms,
            )
        )
    return SemanticSearchOut(
        query=query,
        mode=str(meta.get("mode", mode)),
        latencyMs=int(meta.get("latencyMs", 0)),
        embeddingProvider=str(meta.get("embeddingProvider", "local")),
        candidateCount=int(meta.get("candidateCount", len(out_hits))),
        hits=out_hits,
    )


@router.post("/tools/execute", response_model=ToolExecuteResponse)
async def execute_tool(
    payload: ToolExecuteRequest,
    principal: Annotated[Principal, Depends(require_permission("tools:execute_read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ToolExecuteResponse:
    service = ExecutionLifecycleService(db, principal)
    execution, approval, blocked = await service.submit_execution(
        server_id=payload.serverId,
        tool_id=payload.toolId,
        arguments=payload.arguments,
        source=payload.source,
        idempotency_key=payload.idempotencyKey,
        timeout_ms=payload.timeoutMs,
    )
    return ToolExecuteResponse(
        execution=map_execution(execution),
        approvalCreated=map_approval(approval) if approval else None,
        blocked=blocked,
    )


@router.get("/resources")
async def list_resources(
    principal: Annotated[Principal, Depends(require_permission("resources:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, list]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    res_rows, tpl_rows = await repo.list_resources()
    return {
        "resources": [map_resource(r, s).model_dump(mode="json") for r, s in res_rows],
        "templates": [map_resource_template(rt, s).model_dump(mode="json") for rt, s in tpl_rows],
    }


@router.post("/resources/{resource_id}/read")
async def read_resource(
    resource_id: str,
    principal: Annotated[Principal, Depends(require_permission("resources:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, str | bool]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    res = await find_one(db, McpResource, {"id": uuid.UUID(resource_id), "workspace_id": ws_uuid})
    if res is None:
        raise AppError("RESOURCE_NOT_FOUND", "Resource not found", status_code=404)

    srv = await find_one(db, McpServer, {"id": res.server_id})
    if srv is None:
        raise AppError("SERVER_NOT_FOUND", "MCP server not found", status_code=404)
    upstream_uri = res.uri
    ns_prefix = f"nexus://{srv.namespace}/"
    if upstream_uri.startswith(ns_prefix):
        upstream_uri = upstream_uri[len(ns_prefix) :]
    env_vars, headers = await mcp_client_manager.resolve_server_credentials(
        db, srv, user_id=_principal_user_uuid(principal), require_user_auth=True
    )
    async with open_mcp_session(
        transport=srv.transport,
        stdio_config=srv.stdio_config,
        http_config=srv.http_config,
        resolved_env=env_vars,
        resolved_headers=headers,
    ) as opened:
        read_res = await opened.session.read_resource(upstream_uri)  # type: ignore[arg-type]
        parts: list[str] = []
        for item in read_res.contents:
            if isinstance(item, types.TextResourceContents):
                parts.append(item.text)
        content = "\n".join(parts)
        res.preview_content = content[:8192]
        await save_doc(db, res)
        return {
            "uri": res.uri,
            "mimeType": res.mime_type,
            "content": content,
            "readAt": datetime.now(UTC).isoformat(),
        }


@router.post("/resources/{resource_id}/toggle-subscribe", response_model=ResourceOut)
async def toggle_resource_subscription(
    resource_id: str,
    principal: Annotated[Principal, Depends(require_permission("resources:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ResourceOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    res = await find_one(db, McpResource, {"id": uuid.UUID(resource_id), "workspace_id": ws_uuid})
    if res is None:
        raise AppError("RESOURCE_NOT_FOUND", "Resource not found", status_code=404)
    if not res.supports_subscription:
        raise AppError("SUBSCRIPTION_UNSUPPORTED", "Server does not support resource subscriptions", status_code=400)

    srv = await find_one(db, McpServer, {"id": res.server_id})
    if srv is None:
        raise AppError("SERVER_NOT_FOUND", "MCP server not found", status_code=404)
    env_vars, headers = await mcp_client_manager.resolve_server_credentials(
        db, srv, user_id=_principal_user_uuid(principal), require_user_auth=True
    )
    async with open_mcp_session(
        transport=srv.transport,
        stdio_config=srv.stdio_config,
        http_config=srv.http_config,
        resolved_env=env_vars,
        resolved_headers=headers,
    ) as opened:
        if res.subscribed:
            await opened.session.unsubscribe_resource(res.uri)  # type: ignore[arg-type]
        else:
            await opened.session.subscribe_resource(res.uri)  # type: ignore[arg-type]

    res.subscribed = not res.subscribed
    await save_doc(db, res)
    return map_resource(res, srv)


@router.get("/prompts", response_model=list[PromptOut])
async def list_prompts(
    principal: Annotated[Principal, Depends(require_permission("prompts:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[PromptOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    rows = await repo.list_prompts()
    return [map_prompt(p, s) for p, s in rows]


@router.post("/prompts/{prompt_id}/render")
async def render_prompt(
    prompt_id: str,
    payload: PromptRenderRequest,
    principal: Annotated[Principal, Depends(require_permission("prompts:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, str]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    prompt = await find_one(db, McpPrompt, {"id": uuid.UUID(prompt_id), "workspace_id": ws_uuid})
    if prompt is None:
        raise AppError("PROMPT_NOT_FOUND", "Prompt not found", status_code=404)

    srv = await find_one(db, McpServer, {"id": prompt.server_id})
    if srv is None:
        raise AppError("SERVER_NOT_FOUND", "MCP server not found", status_code=404)
    env_vars, headers = await mcp_client_manager.resolve_server_credentials(
        db, srv, user_id=_principal_user_uuid(principal), require_user_auth=True
    )
    async with open_mcp_session(
        transport=srv.transport,
        stdio_config=srv.stdio_config,
        http_config=srv.http_config,
        resolved_env=env_vars,
        resolved_headers=headers,
    ) as opened:
        res = await opened.session.get_prompt(prompt.name, arguments=payload.arguments)
        rendered = "\n".join(
            m.content.text for m in res.messages if isinstance(m.content, types.TextContent)
        )
        return {
            "promptName": prompt.name,
            "rendered": rendered,
            "generatedAt": datetime.now(UTC).isoformat(),
        }


@router.get("/inspector/messages", response_model=list[ProtocolMessageOut])
async def list_inspector_messages(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[ProtocolMessageOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    rows = await repo.list_protocol_messages()
    return [map_protocol_message(m, s) for m, s in rows]


@router.post("/inspector/send", response_model=ProtocolMessageOut)
async def send_inspector_message(
    payload: InspectorSendRequest,
    principal: Annotated[Principal, Depends(require_permission("tools:execute_read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ProtocolMessageOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    repo = WorkspaceRepository(db, ws_uuid)
    srv = await repo.get_server(uuid.UUID(payload.serverId))
    if srv is None:
        raise AppError("SERVER_NOT_FOUND", "MCP server not found", status_code=404)

    settings = get_settings()
    diagnostic = bool(
        payload.diagnosticMode and (settings.mcp_diagnostic_raw_logging or "security:write" in principal.permissions)
    )
    req_id = f"rpc-{uuid.uuid4().hex[:6]}"
    tools = await repo.list_tools(server_id=srv.id)
    tool_name = str(payload.params.get("name", ""))
    matched_tool = next((t for t, _, _ in tools if t.name == tool_name), None)
    is_write = payload.method == "tools/call" and (matched_tool is None or matched_tool.operation_type != "read")

    if is_write and not payload.replayWriteAllowed:
        error_obj = {
            "code": -32004,
            "message": "Write-operation replay requires explicit confirmation and authorization in Inspector.",
        }
        msg = ProtocolMessage(
            workspace_id=ws_uuid,
            server_id=srv.id,
            request_id=req_id,
            direction="outbound",
            method=payload.method,
            transport=srv.transport,
            protocol_version=srv.protocol_version,
            duration_ms=10,
            status_code=403,
            is_write_operation=True,
            request_payload={"jsonrpc": "2.0", "id": req_id, **_safe_metadata_envelope(payload.method, payload.params, diagnostic)},
            response_payload={"jsonrpc": "2.0", "id": req_id, "error": error_obj},
            error_object=error_obj,
        )
        await insert_doc(db, msg)
        return map_protocol_message(msg, srv)

    # Route mutating tools/call through ExecutionLifecycleService so policies & approvals are never bypassed
    if payload.method == "tools/call" and matched_tool is not None:
        exec_svc = ExecutionLifecycleService(db, principal)
        execution, approval, _ = await exec_svc.submit_execution(
            server_id=str(srv.id),
            tool_id=str(matched_tool.id),
            arguments=dict(payload.params.get("arguments") or {}),
            source="inspector",
        )
        resp_body: dict[str, Any] = (
            {"jsonrpc": "2.0", "id": req_id, "result": execution.sanitized_output or {"status": execution.status}}
            if execution.status == "succeeded"
            else {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32005,
                    "message": execution.error_message or execution.status,
                    "approvalId": str(approval.id) if approval else None,
                },
            }
        )
        msg = ProtocolMessage(
            workspace_id=ws_uuid,
            server_id=srv.id,
            request_id=req_id,
            direction="outbound",
            method=payload.method,
            transport=srv.transport,
            protocol_version=srv.protocol_version,
            duration_ms=execution.duration_ms or 0,
            status_code=200 if execution.status == "succeeded" else 403,
            is_write_operation=is_write,
            request_payload={"jsonrpc": "2.0", "id": req_id, **_safe_metadata_envelope(payload.method, payload.params, diagnostic)},
            response_payload=resp_body,
            error_object=resp_body.get("error"),
        )
        await insert_doc(db, msg)
        return map_protocol_message(msg, srv)

    started = time.perf_counter()
    env_vars, headers = await mcp_client_manager.resolve_server_credentials(
        db, srv, user_id=_principal_user_uuid(principal), require_user_auth=True
    )
    try:
        async with open_mcp_session(
            transport=srv.transport,
            stdio_config=srv.stdio_config,
            http_config=srv.http_config,
            resolved_env=env_vars,
            resolved_headers=headers,
        ) as opened:
            result_payload: dict[str, Any]
            if payload.method == "initialize":
                result_payload = opened.init_result.model_dump(mode="json", exclude_none=True)
            elif payload.method == "tools/list":
                lt = await opened.session.list_tools(cursor=payload.params.get("cursor"))
                result_payload = lt.model_dump(mode="json", exclude_none=True)
            elif payload.method == "resources/list":
                lr = await opened.session.list_resources(cursor=payload.params.get("cursor"))
                result_payload = lr.model_dump(mode="json", exclude_none=True)
            elif payload.method == "resources/read":
                rr = await opened.session.read_resource(payload.params["uri"])
                result_payload = rr.model_dump(mode="json", exclude_none=True)
            elif payload.method == "prompts/list":
                lp = await opened.session.list_prompts(cursor=payload.params.get("cursor"))
                result_payload = lp.model_dump(mode="json", exclude_none=True)
            elif payload.method == "prompts/get":
                gp = await opened.session.get_prompt(str(payload.params["name"]), arguments=payload.params.get("arguments"))
                result_payload = gp.model_dump(mode="json", exclude_none=True)
            else:
                raise McpError(types.ErrorData(code=-32601, message=f"Unsupported inspector method: {payload.method}"))

        elapsed = max(1, int((time.perf_counter() - started) * 1000))
        msg = ProtocolMessage(
            workspace_id=ws_uuid,
            server_id=srv.id,
            request_id=req_id,
            direction="outbound",
            method=payload.method,
            transport=srv.transport,
            protocol_version=opened.negotiated_protocol,
            duration_ms=elapsed,
            status_code=200,
            is_write_operation=False,
            request_payload={"jsonrpc": "2.0", "id": req_id, **_safe_metadata_envelope(payload.method, payload.params, diagnostic)},
            response_payload={
                "jsonrpc": "2.0",
                "id": req_id,
                "result": result_payload if diagnostic else {"summary": "OK (enable diagnosticMode for raw payload)"},
            },
        )
    except McpError as exc:
        elapsed = max(1, int((time.perf_counter() - started) * 1000))
        err_obj = {"code": exc.error.code, "message": exc.error.message}
        msg = ProtocolMessage(
            workspace_id=ws_uuid,
            server_id=srv.id,
            request_id=req_id,
            direction="outbound",
            method=payload.method,
            transport=srv.transport,
            protocol_version=srv.protocol_version,
            duration_ms=elapsed,
            status_code=502,
            is_write_operation=False,
            request_payload={"jsonrpc": "2.0", "id": req_id, **_safe_metadata_envelope(payload.method, payload.params, diagnostic)},
            response_payload={"jsonrpc": "2.0", "id": req_id, "error": err_obj},
            error_object=err_obj,
        )
    await insert_doc(db, msg)
    return map_protocol_message(msg, srv)
