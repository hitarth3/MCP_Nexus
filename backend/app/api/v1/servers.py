import math
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.exceptions import AppError
from app.core.logging import correlation_id_ctx
from app.core.security import encrypt_secret, mask_secret_preview
from app.db.base import delete_doc, delete_many_docs, find_many, find_one, insert_doc, save_doc, update_fields
from app.db.session import MongoDatabase, get_db
from app.mcp.client_manager import mcp_client_manager
from app.mcp.discovery import discover_and_sync_server
from app.mcp.security import validate_stdio_command, validate_upstream_http_url
from app.mcp.transports import SUPPORTED_PROTOCOL_REVISIONS
from app.models.mcp import (
    McpPrompt,
    McpResource,
    McpResourceTemplate,
    McpServer,
    McpTool,
    ProtocolMessage,
    ServerCapability,
    ServerConnectionMetadata,
    ServerCredential,
    ToolSchemaVersion,
)
from app.observability.realtime import realtime_bus
from app.rag.indexer import tool_indexer
from app.repositories.workspace_repo import WorkspaceRepository
from app.schemas.common import PaginatedResponse
from app.schemas.mcp import (
    ServerActionTestOut,
    ServerCreate,
    ServerOut,
    ServerSyncOut,
    ServerUpdate,
)
from app.security.rbac import Principal, require_permission
from app.services.mappers import (
    map_execution,
    map_prompt,
    map_protocol_message,
    map_resource,
    map_server,
    map_tool,
)

router = APIRouter(prefix="/servers", tags=["MCP Servers"])

LIFECYCLE_PROTOCOLS = set(SUPPORTED_PROTOCOL_REVISIONS)


def _validate_server_transport_security(
    transport: str, stdio_cfg: dict | None, http_cfg: dict | None
) -> None:
    try:
        if transport == "stdio" and stdio_cfg:
            validate_stdio_command(
                str(stdio_cfg.get("command", "")),
                [str(a) for a in (stdio_cfg.get("args") or [])],
                cwd=stdio_cfg.get("cwd"),
            )
        elif transport in {"streamable_http", "sse"} and http_cfg:
            validate_upstream_http_url(str(http_cfg.get("endpointUrl", "")))
    except ValueError as exc:
        raise AppError("UNSAFE_SERVER_CONFIGURATION", str(exc), status_code=422) from exc


async def _load_server_bundle(
    db: MongoDatabase, ws_uuid: uuid.UUID, server_id: str
) -> tuple[McpServer, ServerConnectionMetadata | None, ServerCapability | None]:
    try:
        sid = uuid.UUID(server_id)
    except ValueError as exc:
        raise AppError("INVALID_IDENTIFIER", "Invalid server UUID", status_code=400) from exc
    repo = WorkspaceRepository(db, ws_uuid)
    srv = await repo.get_server(sid)
    if srv is None:
        raise AppError("SERVER_NOT_FOUND", "MCP server not found in workspace", status_code=404)
    meta = await find_one(db, ServerConnectionMetadata, {"server_id": srv.id})
    cap = await find_one(db, ServerCapability, {"server_id": srv.id})
    return srv, meta, cap


@router.get("", response_model=PaginatedResponse[ServerOut])
async def list_servers(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    search: str | None = None,
    status: str | None = None,
    transport: str | None = None,
    page: int = 1,
    pageSize: int = 20,
) -> PaginatedResponse[ServerOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    rows, total = await repo.list_servers(
        search=search, status=status, transport=transport, page=page, page_size=min(max(1, pageSize), 100)
    )
    items = [map_server(srv, meta, cap) for srv, meta, cap in rows]
    total_pages = max(1, math.ceil(total / pageSize))
    return PaginatedResponse(items=items, total=total, page=page, pageSize=pageSize, totalPages=total_pages)


@router.post("", response_model=ServerOut, status_code=status.HTTP_201_CREATED)
async def create_server(
    payload: ServerCreate,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    repo = WorkspaceRepository(db, ws_uuid)
    if await repo.get_server_by_namespace(payload.namespace) is not None:
        raise AppError(
            "DUPLICATE_NAMESPACE", f"Namespace '{payload.namespace}' already exists in workspace", status_code=422
        )

    stdio_dict = payload.stdioConfig.model_dump() if payload.stdioConfig else None
    http_dict = payload.httpConfig.model_dump() if payload.httpConfig else None
    auth_dict = payload.authConfig.model_dump() if payload.authConfig else None
    _validate_server_transport_security(payload.transport, stdio_dict, http_dict)

    srv = McpServer(
        workspace_id=ws_uuid,
        name=payload.name,
        namespace=payload.namespace,
        description=payload.description,
        transport=payload.transport,
        status="disconnected",
        enabled=True,
        protocol_version=payload.protocolVersion,
        supports_lifecycle_init=payload.protocolVersion in LIFECYCLE_PROTOCOLS,
        trust_level="internal",
        owner_team=payload.ownerTeam,
        tags=payload.tags,
        stdio_config=stdio_dict,
        http_config=http_dict,
        auth_config=auth_dict,
        is_mock_adapter=False,
        replica_group=payload.replicaGroup,
        routing_priority=payload.routingPriority,
        max_concurrency=payload.maxConcurrency,
    )
    await insert_doc(db, srv)

    if payload.httpConfig and payload.httpConfig.credentialRef:
        cred_ref = payload.httpConfig.credentialRef
        existing_cred = await find_one(
            db, ServerCredential, {"workspace_id": ws_uuid, "reference_uri": cred_ref}
        )
        if existing_cred is None:
            await insert_doc(
                db,
                ServerCredential(
                    workspace_id=ws_uuid,
                    server_id=srv.id,
                    reference_uri=cred_ref,
                    label=f"{srv.name} Credential",
                    credential_type=payload.httpConfig.authType,
                    encrypted_secret=encrypt_secret(cred_ref),
                    masked_preview=mask_secret_preview(cred_ref),
                    rotated_at=datetime.now(UTC),
                ),
            )

    meta = ServerConnectionMetadata(
        server_id=srv.id,
        latency_ms=None,
        uptime_percent=100.0,
        connection_phase="configured",
        circuit_state="closed",
        consecutive_failures=0,
        latency_history=[],
    )
    cap = ServerCapability(
        server_id=srv.id,
        capabilities_json={},
        tool_count=0,
        resource_count=0,
        prompt_count=0,
    )
    await insert_doc(db, meta)
    await insert_doc(db, cap)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="server.registered",
        resource_type="server",
        resource_name=srv.namespace,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
        details={"transport": srv.transport, "protocolVersion": srv.protocol_version},
    )
    out = map_server(srv, meta, cap)
    await realtime_bus.publish(
        workspace_id=principal.workspace_id,
        event_type="server.updated",
        payload=out.model_dump(mode="json"),
        correlation_id=correlation_id_ctx.get(),
    )
    return out


@router.get("/{server_id}")
async def get_server_details(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, meta, cap = await _load_server_bundle(db, ws_uuid, server_id)
    repo = WorkspaceRepository(db, ws_uuid)

    tools = await repo.list_tools(server_id=srv.id)
    resources = [r for r, _ in (await repo.list_resources())[0] if r.server_id == srv.id]
    prompts = [p for p, _ in await repo.list_prompts() if p.server_id == srv.id]
    msgs = await repo.list_protocol_messages(server_id=srv.id)
    execs, _ = await repo.list_executions(page=1, page_size=25)
    srv_execs = [e for e in execs if e.server_id == srv.id]

    return {
        "server": map_server(srv, meta, cap).model_dump(mode="json"),
        "tools": [map_tool(t, s, sv).model_dump(mode="json") for t, s, sv in tools],
        "resources": [map_resource(r, srv).model_dump(mode="json") for r in resources],
        "prompts": [map_prompt(p, srv).model_dump(mode="json") for p in prompts],
        "protocolMessages": [map_protocol_message(m, s).model_dump(mode="json") for m, s in msgs],
        "executions": [map_execution(e).model_dump(mode="json") for e in srv_execs],
    }


@router.patch("/{server_id}", response_model=ServerOut)
async def update_server(
    server_id: str,
    payload: ServerUpdate,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, meta, cap = await _load_server_bundle(db, ws_uuid, server_id)
    next_stdio = payload.stdioConfig.model_dump() if payload.stdioConfig else srv.stdio_config
    next_http = payload.httpConfig.model_dump() if payload.httpConfig else srv.http_config
    _validate_server_transport_security(srv.transport, next_stdio, next_http)

    if payload.name is not None:
        srv.name = payload.name
    if payload.description is not None:
        srv.description = payload.description
    if payload.protocolVersion is not None:
        srv.protocol_version = payload.protocolVersion
        srv.supports_lifecycle_init = payload.protocolVersion in LIFECYCLE_PROTOCOLS
    if payload.ownerTeam is not None:
        srv.owner_team = payload.ownerTeam
    if payload.tags is not None:
        srv.tags = payload.tags
    if payload.stdioConfig is not None:
        srv.stdio_config = next_stdio
    if payload.httpConfig is not None:
        srv.http_config = next_http
    if payload.authConfig is not None:
        srv.auth_config = payload.authConfig.model_dump()

    await save_doc(db, srv)
    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="server.updated",
        resource_type="server",
        resource_name=srv.namespace,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
    )
    return map_server(srv, meta, cap)


@router.delete("/{server_id}")
async def delete_server(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:delete"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, bool]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, _, _ = await _load_server_bundle(db, ws_uuid, server_id)
    ns = srv.namespace
    srv_uuid = srv.id

    # Cascade cleanup for server-owned metadata and catalog documents (executions retain snapshots)
    tools = await find_many(db, McpTool, {"server_id": srv_uuid})
    if tools:
        await delete_many_docs(db, ToolSchemaVersion, {"tool_id": {"$in": [str(t.id) for t in tools]}})
    await delete_many_docs(db, McpTool, {"server_id": srv_uuid})
    await delete_many_docs(db, McpResource, {"server_id": srv_uuid})
    await delete_many_docs(db, McpResourceTemplate, {"server_id": srv_uuid})
    await delete_many_docs(db, McpPrompt, {"server_id": srv_uuid})
    await delete_many_docs(db, ProtocolMessage, {"server_id": srv_uuid})
    await delete_many_docs(db, ServerConnectionMetadata, {"server_id": srv_uuid})
    await delete_many_docs(db, ServerCapability, {"server_id": srv_uuid})
    await update_fields(db, ServerCredential, {"server_id": srv_uuid}, {"server_id": None})
    await delete_doc(db, McpServer, srv_uuid)

    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="server.deleted",
        resource_type="server",
        resource_name=ns,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
    )
    await tool_indexer.remove_server(ws_uuid, srv_uuid)
    return {"deleted": True}


@router.post("/{server_id}/connect", response_model=ServerOut)
async def connect_server(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, meta, cap = await _load_server_bundle(db, ws_uuid, server_id)

    srv.enabled = True
    probe, caps_dict = await mcp_client_manager.probe_and_initialize(db, srv)
    srv.status = "healthy" if probe.reachable else "disconnected"
    srv.protocol_version = probe.protocol_version
    await save_doc(db, srv)
    if meta:
        meta.latency_ms = probe.latency_ms
        meta.last_health_check = datetime.now(UTC)
        meta.connection_phase = "healthy" if probe.reachable else "disconnected"
        meta.last_error = None if probe.reachable else probe.message
        await save_doc(db, meta)
    if probe.reachable and caps_dict is not None and cap:
        cap.capabilities_json = caps_dict
        await save_doc(db, cap)
    if probe.reachable:
        await discover_and_sync_server(db, srv)
        srv, meta, cap = await _load_server_bundle(db, ws_uuid, server_id)

    out = map_server(srv, meta, cap)
    await realtime_bus.publish(
        workspace_id=principal.workspace_id, event_type="server.updated", payload=out.model_dump(mode="json")
    )
    return out


@router.post("/{server_id}/disconnect", response_model=ServerOut)
async def disconnect_server(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, meta, cap = await _load_server_bundle(db, ws_uuid, server_id)
    srv.status = "disconnected"
    await save_doc(db, srv)
    if meta:
        meta.latency_ms = None
        meta.connection_phase = "disconnected"
        await save_doc(db, meta)
    out = map_server(srv, meta, cap)
    await realtime_bus.publish(
        workspace_id=principal.workspace_id, event_type="server.updated", payload=out.model_dump(mode="json")
    )
    return out


@router.post("/{server_id}/reconnect", response_model=ServerOut)
async def reconnect_server(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerOut:
    return await connect_server(server_id, principal, db)


@router.post("/{server_id}/test", response_model=ServerActionTestOut)
async def test_server_connection(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerActionTestOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, meta, _ = await _load_server_bundle(db, ws_uuid, server_id)

    probe, _ = await mcp_client_manager.probe_and_initialize(db, srv, retries=1)
    if meta:
        meta.last_health_check = datetime.now(UTC)
        meta.latency_ms = probe.latency_ms
        meta.connection_phase = "healthy" if probe.reachable else "disconnected"
        await save_doc(db, meta)
    return ServerActionTestOut(
        reachable=probe.reachable,
        latencyMs=probe.latency_ms,
        protocolVersion=probe.protocol_version,
        message=probe.message,
    )


@router.post("/{server_id}/sync", response_model=ServerSyncOut)
async def sync_server_capabilities(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerSyncOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, _, _ = await _load_server_bundle(db, ws_uuid, server_id)

    sync_res = await discover_and_sync_server(db, srv)
    srv, meta, cap = await _load_server_bundle(db, ws_uuid, server_id)
    return ServerSyncOut(
        server=map_server(srv, meta, cap),
        syncedTools=int(sync_res["syncedTools"]),
        syncedResources=int(sync_res["syncedResources"]),
        syncedPrompts=int(sync_res["syncedPrompts"]),
    )


@router.post("/{server_id}/toggle-disable", response_model=ServerOut)
async def toggle_disable_server(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    srv, meta, cap = await _load_server_bundle(db, ws_uuid, server_id)
    srv.enabled = not srv.enabled
    srv.status = "healthy" if srv.enabled else "disabled"
    await save_doc(db, srv)
    if meta:
        meta.connection_phase = "healthy" if srv.enabled else "disabled"
        await save_doc(db, meta)
    await tool_indexer.sync_server(db, srv)
    return map_server(srv, meta, cap)


@router.get("/{server_id}/health", response_model=ServerActionTestOut)
async def server_health(
    server_id: str,
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ServerActionTestOut:
    return await test_server_connection(server_id, principal, db)
