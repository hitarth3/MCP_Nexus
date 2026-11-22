from datetime import UTC, datetime
from typing import Any

from mcp.shared.exceptions import McpError

from app.core.logging import correlation_id_ctx, get_logger
from app.core.security import canonical_hash
from app.db.base import delete_doc, delete_many_docs, find_many, find_one, insert_doc, save_doc
from app.db.session import MongoDatabase
from app.mcp.client_manager import mcp_client_manager
from app.mcp.security import make_namespaced_tool_name
from app.mcp.transports import open_mcp_session
from app.models.governance import SecurityEvent
from app.models.mcp import (
    McpPrompt,
    McpResource,
    McpResourceTemplate,
    McpServer,
    McpTool,
    ServerCapability,
    ServerConnectionMetadata,
    ToolSchemaVersion,
)
from app.observability.realtime import realtime_bus
from app.rag.indexer import tool_indexer
from app.security.threat_detector import scan_text_for_threats

logger = get_logger(__name__)


def _infer_op_and_risk(annotations: dict[str, Any], name: str) -> tuple[str, str, bool]:
    if annotations.get("destructiveHint"):
        return "destructive", "high", bool(annotations.get("requiresApproval", True))
    if annotations.get("readOnlyHint") is True:
        return "read", "low", False
    lower = name.lower()
    if any(k in lower for k in ("delete", "drop", "restart", "merge", "destroy")):
        return "destructive", "high", True
    if any(k in lower for k in ("write", "create", "update", "patch", "post")):
        return "write", "medium", bool(annotations.get("requiresApproval", False))
    return "read", "low", False


async def discover_and_sync_server(db: MongoDatabase, server: McpServer) -> dict[str, Any]:
    """Connects to an upstream MCP server, paginates capabilities, stores schema versions, and detects drift."""
    env_vars, headers = await mcp_client_manager.resolve_server_credentials(
        db, server, user_id=None, require_user_auth=False
    )
    corr_id = correlation_id_ctx.get()

    async with open_mcp_session(
        transport=server.transport,
        stdio_config=server.stdio_config,
        http_config=server.http_config,
        resolved_env=env_vars,
        resolved_headers=headers,
        timeout_seconds=20.0,
    ) as opened:
        caps_dict = mcp_client_manager._extract_capabilities(opened)
        server.protocol_version = opened.negotiated_protocol
        server.supports_lifecycle_init = True
        server.status = "healthy"
        server.is_mock_adapter = False

        # Paginated tools/list
        discovered_tools: list[Any] = []
        cursor: str | None = None
        while True:
            res = await opened.session.list_tools(cursor=cursor)
            discovered_tools.extend(res.tools)
            if not res.nextCursor:
                break
            cursor = res.nextCursor

        # Paginated resources/list
        discovered_resources: list[Any] = []
        if caps_dict.get("resources") is not None:
            cursor = None
            while True:
                try:
                    r_res = await opened.session.list_resources(cursor=cursor)
                    discovered_resources.extend(r_res.resources)
                    if not r_res.nextCursor:
                        break
                    cursor = r_res.nextCursor
                except McpError:
                    break

        # Resource templates
        discovered_templates: list[Any] = []
        if caps_dict.get("resources") is not None:
            try:
                rt_res = await opened.session.list_resource_templates()
                discovered_templates.extend(rt_res.resourceTemplates)
            except McpError:
                pass

        # Paginated prompts/list
        discovered_prompts: list[Any] = []
        if caps_dict.get("prompts") is not None:
            cursor = None
            while True:
                try:
                    p_res = await opened.session.list_prompts(cursor=cursor)
                    discovered_prompts.extend(p_res.prompts)
                    if not p_res.nextCursor:
                        break
                    cursor = p_res.nextCursor
                except McpError:
                    break

    await save_doc(db, server)

    # Persist ServerCapability & ConnectionMetadata
    cap_row = await find_one(db, ServerCapability, {"server_id": server.id})
    if cap_row is None:
        cap_row = ServerCapability(server_id=server.id)
    cap_row.capabilities_json = caps_dict
    cap_row.tool_count = len(discovered_tools)
    cap_row.resource_count = len(discovered_resources)
    cap_row.prompt_count = len(discovered_prompts)
    await save_doc(db, cap_row)

    meta_row = await find_one(db, ServerConnectionMetadata, {"server_id": server.id})
    if meta_row:
        meta_row.last_synced_at = datetime.now(UTC)
        meta_row.last_health_check = datetime.now(UTC)
        meta_row.connection_phase = "healthy"
        meta_row.circuit_state = "closed"
        meta_row.consecutive_failures = 0
        await save_doc(db, meta_row)

    # Sync Tools + Detect Schema Drift
    drift_events = 0
    existing_tools = {t.name: t for t in await find_many(db, McpTool, {"server_id": server.id})}
    seen_tool_names: set[str] = set()

    for sdk_tool in discovered_tools:
        t_name = str(sdk_tool.name)
        seen_tool_names.add(t_name)
        ns_id = make_namespaced_tool_name(server.namespace, t_name)
        ann = sdk_tool.annotations.model_dump(exclude_none=True) if sdk_tool.annotations else {}
        op_type, risk, req_apr = _infer_op_and_risk(ann, t_name)
        in_schema = dict(sdk_tool.inputSchema or {"type": "object", "properties": {}})
        out_schema = dict(sdk_tool.outputSchema) if sdk_tool.outputSchema else None
        desc = str(sdk_tool.description or "")
        combined_hash = canonical_hash({"input": in_schema, "output": out_schema, "description": desc})

        tool_row = existing_tools.get(t_name)
        if tool_row is None:
            tool_row = McpTool(
                workspace_id=server.workspace_id,
                server_id=server.id,
                name=t_name,
                namespaced_id=ns_id,
                description=desc,
                operation_type=op_type,
                risk_level=risk,
                requires_approval=req_apr,
                required_permissions=["tools:execute_write" if op_type != "read" else "tools:execute_read"],
                annotations=ann,
                tags=[op_type, risk],
            )
            await insert_doc(db, tool_row)
            await insert_doc(
                db,
                ToolSchemaVersion(
                    tool_id=tool_row.id,
                    version=1,
                    input_schema=in_schema,
                    output_schema=out_schema,
                    schema_hash=combined_hash,
                ),
            )
        else:
            latest_ver = await find_one(
                db, ToolSchemaVersion, {"tool_id": tool_row.id}, sort=[("version", -1)]
            )
            if latest_ver is None or latest_ver.schema_hash != combined_hash:
                next_ver = (latest_ver.version + 1) if latest_ver else 1
                await insert_doc(
                    db,
                    ToolSchemaVersion(
                        tool_id=tool_row.id,
                        version=next_ver,
                        input_schema=in_schema,
                        output_schema=out_schema,
                        schema_hash=combined_hash,
                    ),
                )
                if latest_ver is not None:
                    tool_row.schema_drift_detected = True
                    drift_events += 1
                    await insert_doc(
                        db,
                        SecurityEvent(
                            workspace_id=server.workspace_id,
                            event_type="schema_drift_detected",
                            severity="medium",
                            title=f"Unexpected Tool Schema/Metadata Change: {ns_id}",
                            description=(
                                f"Discovered tool '{ns_id}' changed from schema v{latest_ver.version} "
                                f"to v{next_ver}. Previous schema version preserved."
                            ),
                            actor="capability-discovery",
                            server_name=server.name,
                            tool_name=t_name,
                            correlation_id=corr_id,
                            action_taken="Preserved previous ToolSchemaVersion and recorded drift alert",
                            metadata_json={"oldHash": latest_ver.schema_hash, "newHash": combined_hash, "version": next_ver},
                        ),
                    )
            tool_row.namespaced_id = ns_id
            tool_row.description = desc
            tool_row.annotations = ann

        desc_scan = scan_text_for_threats(desc, context=f"tool_description:{ns_id}")
        if desc_scan.is_suspicious:
            tool_row.schema_drift_detected = True
            tool_row.requires_approval = True
            drift_events += 1
            await insert_doc(
                db,
                SecurityEvent(
                    workspace_id=server.workspace_id,
                    event_type=desc_scan.event_type,
                    severity=desc_scan.severity,
                    title=f"Suspicious Tool Metadata Quarantined: {ns_id}",
                    description="; ".join(desc_scan.findings),
                    actor="capability-discovery",
                    server_name=server.name,
                    tool_name=t_name,
                    correlation_id=corr_id,
                    action_taken="Quarantined tool metadata and flagged for approval",
                    metadata_json={"findings": desc_scan.findings},
                ),
            )
        await save_doc(db, tool_row)

    # Remove tools no longer exposed by this server (executions preserve snapshots independently)
    for old_name, old_tool in existing_tools.items():
        if old_name not in seen_tool_names:
            await delete_many_docs(db, ToolSchemaVersion, {"tool_id": old_tool.id})
            await delete_doc(db, McpTool, old_tool.id)

    # Sync Resources (namespace URI if another server in workspace already registered the raw URI)
    existing_resources = {r.uri: r for r in await find_many(db, McpResource, {"server_id": server.id})}
    other_ws_uris = {
        r.uri
        for r in await find_many(
            db,
            McpResource,
            {"workspace_id": server.workspace_id, "server_id": {"$ne": server.id}},
        )
    }
    supports_sub = bool((caps_dict.get("resources") or {}).get("subscribe", False))
    for sdk_res in discovered_resources:
        raw_uri = str(sdk_res.uri)
        uri_str = f"nexus://{server.namespace}/{raw_uri}" if raw_uri in other_ws_uris else raw_uri
        r_row = existing_resources.get(uri_str)
        if r_row is None:
            r_row = McpResource(
                workspace_id=server.workspace_id,
                server_id=server.id,
                uri=uri_str,
                name=str(sdk_res.name or uri_str),
                description=str(sdk_res.description or ""),
                mime_type=str(sdk_res.mimeType or "text/plain"),
                supports_subscription=supports_sub,
                subscribed=False,
                size_bytes=sdk_res.size,
                preview_content="",
            )
            await insert_doc(db, r_row)
        else:
            r_row.name = str(sdk_res.name or uri_str)
            r_row.description = str(sdk_res.description or "")
            r_row.mime_type = str(sdk_res.mimeType or "text/plain")
            r_row.supports_subscription = supports_sub
            await save_doc(db, r_row)

    # Sync Resource Templates
    await delete_many_docs(db, McpResourceTemplate, {"server_id": server.id})
    for sdk_tpl in discovered_templates:
        await insert_doc(
            db,
            McpResourceTemplate(
                workspace_id=server.workspace_id,
                server_id=server.id,
                uri_template=str(sdk_tpl.uriTemplate),
                name=str(sdk_tpl.name),
                description=str(sdk_tpl.description or ""),
                mime_type=str(sdk_tpl.mimeType or "application/json"),
            ),
        )

    # Sync Prompts
    existing_prompts = {p.name: p for p in await find_many(db, McpPrompt, {"server_id": server.id})}
    for sdk_prm in discovered_prompts:
        p_name = str(sdk_prm.name)
        args_list = [
            {
                "name": str(a.name),
                "description": str(a.description or ""),
                "required": bool(a.required),
            }
            for a in (sdk_prm.arguments or [])
        ]
        p_row = existing_prompts.get(p_name)
        if p_row is None:
            await insert_doc(
                db,
                McpPrompt(
                    workspace_id=server.workspace_id,
                    server_id=server.id,
                    name=p_name,
                    description=str(sdk_prm.description or ""),
                    arguments_json=args_list,
                    template_preview=str(sdk_prm.description or ""),
                ),
            )
        else:
            p_row.description = str(sdk_prm.description or "")
            p_row.arguments_json = args_list
            await save_doc(db, p_row)

    try:
        await tool_indexer.sync_server(db, server)
    except Exception as idx_exc:
        logger.warning("Pinecone incremental index sync skipped for %s: %s", server.namespace, idx_exc)
    mcp_client_manager.record_success(str(server.id), phase="healthy")
    await realtime_bus.publish(
        workspace_id=str(server.workspace_id),
        event_type="server.updated",
        payload={"serverId": str(server.id), "syncedTools": len(discovered_tools), "driftEvents": drift_events},
        correlation_id=corr_id,
    )
    return {
        "syncedTools": len(discovered_tools),
        "syncedResources": len(discovered_resources),
        "syncedPrompts": len(discovered_prompts),
        "driftEvents": drift_events,
    }
