import json
import uuid
from contextvars import ContextVar
from typing import Any
from urllib.parse import quote, unquote

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import McpError
from starlette.types import Receive, Scope, Send

from app.core.logging import correlation_id_ctx, get_logger
from app.core.security import hash_api_secret
from app.db.base import find_many, find_one
from app.db.session import open_db_session
from app.mcp.client_manager import mcp_client_manager
from app.mcp.transports import open_mcp_session
from app.models.identity import ApiClient, Workspace
from app.models.mcp import McpPrompt, McpResource, McpResourceTemplate, McpServer, McpTool, ToolSchemaVersion
from app.security.rbac import ROLE_PERMISSIONS, Principal, resolve_principal_from_token
from app.services.execution_service import ExecutionLifecycleService

logger = get_logger(__name__)

gateway_principal_ctx: ContextVar[Principal | None] = ContextVar("gateway_principal", default=None)

gateway_server = Server("mcp-nexus-gateway")

GATEWAY_PAGE_SIZE = 25


def _require_gw_principal() -> Principal:
    p = gateway_principal_ctx.get()
    if p is None:
        raise McpError(types.ErrorData(code=-32001, message="Unauthorized MCP gateway session"))
    return p


def make_gateway_resource_uri(namespace: str, original_uri: str) -> str:
    return f"nexus://{namespace}/{quote(original_uri, safe='/:')}"


def parse_gateway_resource_uri(gateway_uri: str) -> tuple[str, str]:
    raw = str(gateway_uri)
    if not raw.startswith("nexus://"):
        raise McpError(types.ErrorData(code=-32602, message=f"Expected namespaced nexus:// URI, got '{raw}'"))
    rest = raw[len("nexus://") :]
    if "/" not in rest:
        raise McpError(types.ErrorData(code=-32602, message="Malformed namespaced nexus:// URI"))
    namespace, encoded = rest.split("/", 1)
    return namespace, unquote(encoded)


@gateway_server.list_tools()
async def gw_list_tools(req: types.ListToolsRequest) -> types.ListToolsResult:
    principal = _require_gw_principal()
    if "tools:read" not in principal.permissions:
        raise McpError(types.ErrorData(code=-32003, message="Principal lacks tools:read permission"))

    ws_uuid = uuid.UUID(principal.workspace_id)
    async with open_db_session() as db:
        servers = {
            s.id: s
            for s in await find_many(
                db,
                McpServer,
                {
                    "workspace_id": ws_uuid,
                    "enabled": True,
                    "status": {"$in": ["healthy", "degraded"]},
                },
            )
        }
        srv_ids = [str(sid) for sid in servers]
        tools = (
            await find_many(
                db,
                McpTool,
                {"workspace_id": ws_uuid, "server_id": {"$in": srv_ids}},
                sort=[("namespaced_id", 1)],
            )
            if srv_ids
            else []
        )

        tool_ids = [str(t.id) for t in tools]
        schema_rows = (
            await find_many(db, ToolSchemaVersion, {"tool_id": {"$in": tool_ids}}, sort=[("version", -1)])
            if tool_ids
            else []
        )
        latest_schemas: dict[uuid.UUID, ToolSchemaVersion] = {}
        for sv in schema_rows:
            latest_schemas.setdefault(sv.tool_id, sv)

        tools_out: list[types.Tool] = []
        for tool in tools:
            schema_ver = latest_schemas.get(tool.id)
            ann = types.ToolAnnotations(**(tool.annotations or {})) if tool.annotations else None
            tools_out.append(
                types.Tool(
                    name=tool.namespaced_id,
                    description=f"[{tool.server_id}] {tool.description}",
                    inputSchema=dict(schema_ver.input_schema) if schema_ver else {"type": "object", "properties": {}},
                    outputSchema=dict(schema_ver.output_schema) if schema_ver and schema_ver.output_schema else None,
                    annotations=ann,
                )
            )

    cursor = req.params.cursor if (req is not None and req.params is not None) else None
    offset = int(cursor) if cursor else 0
    page = tools_out[offset : offset + GATEWAY_PAGE_SIZE]
    next_cursor = str(offset + GATEWAY_PAGE_SIZE) if offset + GATEWAY_PAGE_SIZE < len(tools_out) else None
    return types.ListToolsResult(tools=page, nextCursor=next_cursor)


@gateway_server.call_tool(validate_input=False)
async def gw_call_tool(name: str, arguments: dict[str, Any]) -> types.CallToolResult:
    principal = _require_gw_principal()
    if "tools:execute_read" not in principal.permissions:
        raise McpError(types.ErrorData(code=-32003, message="Principal lacks tool execution permission"))

    ws_uuid = uuid.UUID(principal.workspace_id)
    async with open_db_session() as db:
        tool = await find_one(db, McpTool, {"workspace_id": ws_uuid, "namespaced_id": name})
        srv = await find_one(db, McpServer, {"id": tool.server_id, "enabled": True}) if tool else None
        if tool is None or srv is None:
            raise McpError(types.ErrorData(code=-32601, message=f"Unknown or unauthorized tool: {name}"))

        svc = ExecutionLifecycleService(db, principal)
        execution, approval, blocked = await svc.submit_execution(
            server_id=str(srv.id),
            tool_id=str(tool.id),
            arguments=arguments,
            source="gateway",
        )

        if blocked:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=execution.error_message or "Blocked by governance policy")],
                isError=True,
            )

        if approval is not None:
            msg = {
                "status": "awaiting_approval",
                "executionId": str(execution.id),
                "approvalId": str(approval.id),
                "correlationId": execution.correlation_id,
                "message": "Execution paused pending governance approval.",
            }
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(msg))],
                structuredContent=msg,
                isError=True,
            )

        if execution.status != "succeeded":
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=execution.error_message or "Tool execution failed")],
                isError=True,
            )

        out = execution.sanitized_output or {}
        raw_blocks = out.get("content") if isinstance(out, dict) else None
        content_blocks: list[Any] = []
        if isinstance(raw_blocks, list):
            for blk in raw_blocks:
                if blk.get("type") == "text":
                    content_blocks.append(types.TextContent(type="text", text=str(blk.get("text", ""))))
        if not content_blocks:
            content_blocks = [types.TextContent(type="text", text=json.dumps(out))]

        return types.CallToolResult(
            content=content_blocks,
            structuredContent=out.get("structuredContent") if isinstance(out, dict) else None,
            isError=False,
        )


@gateway_server.list_resources()
async def gw_list_resources() -> list[types.Resource]:
    principal = _require_gw_principal()
    if "resources:read" not in principal.permissions:
        raise McpError(types.ErrorData(code=-32003, message="Principal lacks resources:read permission"))
    ws_uuid = uuid.UUID(principal.workspace_id)
    async with open_db_session() as db:
        servers = {
            s.id: s for s in await find_many(db, McpServer, {"workspace_id": ws_uuid, "enabled": True})
        }
        resources = await find_many(db, McpResource, {"workspace_id": ws_uuid})
        return [
            types.Resource(
                uri=(
                    r.uri
                    if r.uri.startswith(f"nexus://{servers[r.server_id].namespace}/")
                    else make_gateway_resource_uri(servers[r.server_id].namespace, r.uri)
                ),  # type: ignore[arg-type]
                name=f"[{servers[r.server_id].namespace}] {r.name}",
                description=r.description,
                mimeType=r.mime_type,
            )
            for r in resources
            if r.server_id in servers
        ]


@gateway_server.list_resource_templates()
async def gw_list_resource_templates() -> list[types.ResourceTemplate]:
    principal = _require_gw_principal()
    if "resources:read" not in principal.permissions:
        raise McpError(types.ErrorData(code=-32003, message="Principal lacks resources:read permission"))
    ws_uuid = uuid.UUID(principal.workspace_id)
    async with open_db_session() as db:
        servers = {
            s.id: s for s in await find_many(db, McpServer, {"workspace_id": ws_uuid, "enabled": True})
        }
        templates = await find_many(db, McpResourceTemplate, {"workspace_id": ws_uuid})
        return [
            types.ResourceTemplate(
                uriTemplate=make_gateway_resource_uri(servers[rt.server_id].namespace, rt.uri_template),
                name=f"[{servers[rt.server_id].namespace}] {rt.name}",
                description=rt.description,
                mimeType=rt.mime_type,
            )
            for rt in templates
            if rt.server_id in servers
        ]


@gateway_server.read_resource()
async def gw_read_resource(uri: Any) -> str:
    principal = _require_gw_principal()
    if "resources:read" not in principal.permissions:
        raise McpError(types.ErrorData(code=-32003, message="Principal lacks resources:read permission"))
    namespace, orig_uri = parse_gateway_resource_uri(str(uri))
    ws_uuid = uuid.UUID(principal.workspace_id)
    async with open_db_session() as db:
        srv = await find_one(
            db, McpServer, {"workspace_id": ws_uuid, "namespace": namespace, "enabled": True}
        )
        res = (
            await find_one(
                db,
                McpResource,
                {
                    "workspace_id": ws_uuid,
                    "server_id": srv.id,
                    "$or": [{"uri": orig_uri}, {"uri": f"nexus://{namespace}/{orig_uri}"}],
                },
            )
            if srv
            else None
        )
        if srv is None or res is None:
            raise McpError(types.ErrorData(code=-32002, message=f"Resource not found: {uri}"))
        if srv.is_mock_adapter:
            return str(res.preview_content)

        upstream_uri = orig_uri
        ns_prefix = f"nexus://{namespace}/"
        if upstream_uri.startswith(ns_prefix):
            upstream_uri = upstream_uri[len(ns_prefix) :]

        user_uuid: uuid.UUID | None = None
        try:
            user_uuid = uuid.UUID(principal.user_id)
        except ValueError:
            pass
        env_vars, headers = await mcp_client_manager.resolve_server_credentials(
            db, srv, user_id=user_uuid, require_user_auth=True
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
            return "\n".join(parts)


@gateway_server.list_prompts()
async def gw_list_prompts() -> list[types.Prompt]:
    principal = _require_gw_principal()
    if "prompts:read" not in principal.permissions:
        raise McpError(types.ErrorData(code=-32003, message="Principal lacks prompts:read permission"))
    ws_uuid = uuid.UUID(principal.workspace_id)
    async with open_db_session() as db:
        servers = {
            s.id: s for s in await find_many(db, McpServer, {"workspace_id": ws_uuid, "enabled": True})
        }
        prompts = await find_many(db, McpPrompt, {"workspace_id": ws_uuid})
        return [
            types.Prompt(
                name=f"{servers[p.server_id].namespace}.{p.name}",
                description=p.description,
                arguments=[
                    types.PromptArgument(
                        name=str(a["name"]),
                        description=str(a.get("description", "")),
                        required=bool(a.get("required", False)),
                    )
                    for a in (p.arguments_json or [])
                ],
            )
            for p in prompts
            if p.server_id in servers
        ]


@gateway_server.get_prompt()
async def gw_get_prompt(name: str, arguments: dict[str, str] | None) -> types.GetPromptResult:
    principal = _require_gw_principal()
    if "prompts:read" not in principal.permissions:
        raise McpError(types.ErrorData(code=-32003, message="Principal lacks prompts:read permission"))
    if "." not in name:
        raise McpError(types.ErrorData(code=-32602, message="Prompt name must be namespaced as <server>.<prompt>"))
    namespace, prompt_name = name.split(".", 1)
    ws_uuid = uuid.UUID(principal.workspace_id)
    async with open_db_session() as db:
        srv = await find_one(
            db, McpServer, {"workspace_id": ws_uuid, "namespace": namespace, "enabled": True}
        )
        prm = (
            await find_one(db, McpPrompt, {"workspace_id": ws_uuid, "server_id": srv.id, "name": prompt_name})
            if srv
            else None
        )
        if srv is None or prm is None:
            raise McpError(types.ErrorData(code=-32602, message=f"Prompt not found: {name}"))
        if not srv.is_mock_adapter:
            prompt_user_uuid: uuid.UUID | None = None
            try:
                prompt_user_uuid = uuid.UUID(principal.user_id)
            except ValueError:
                pass
            env_vars, headers = await mcp_client_manager.resolve_server_credentials(
                db, srv, user_id=prompt_user_uuid, require_user_auth=True
            )
            async with open_mcp_session(
                transport=srv.transport,
                stdio_config=srv.stdio_config,
                http_config=srv.http_config,
                resolved_env=env_vars,
                resolved_headers=headers,
            ) as opened:
                return await opened.session.get_prompt(prompt_name, arguments=arguments)

        rendered = prm.template_preview
        for k, v in (arguments or {}).items():
            rendered = rendered.replace(f"{{{{{k}}}}}", v)
        return types.GetPromptResult(
            description=prm.description,
            messages=[types.PromptMessage(role="user", content=types.TextContent(type="text", text=rendered))],
        )


class AuthenticatedGatewayASGI:
    """ASGI wrapper authenticating /mcp requests and enforcing workspace isolation before MCP dispatch."""

    def __init__(self, session_manager: StreamableHTTPSessionManager) -> None:
        self.session_manager = session_manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.session_manager.handle_request(scope, receive, send)
            return

        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        auth_header = headers.get("authorization")
        ws_header = headers.get("x-workspace-id")
        client_id = headers.get("x-client-id")
        client_secret = headers.get("x-client-secret")
        corr_id = headers.get("x-correlation-id") or f"corr-mcp-{uuid.uuid4().hex[:10]}"

        principal: Principal | None = None
        async with open_db_session() as db:
            if auth_header and auth_header.lower().startswith("bearer "):
                token = auth_header.split(" ", 1)[1].strip()
                try:
                    principal = await resolve_principal_from_token(token, db, requested_workspace_id=ws_header)
                except Exception:
                    principal = None
            elif client_id and client_secret:
                api_client = await find_one(db, ApiClient, {"client_id": client_id, "status": "active"})
                if api_client and api_client.secret_hash == hash_api_secret(client_secret):
                    ws = await find_one(db, Workspace, {"id": api_client.workspace_id})
                    if ws is not None and (not ws_header or ws_header == str(ws.id)):
                        role_perms = ROLE_PERMISSIONS.get(api_client.role_name, ROLE_PERMISSIONS["viewer"])
                        allowed_perms = role_perms & set(api_client.scopes) if api_client.scopes else role_perms
                        principal = Principal(
                            user_id=str(api_client.id),
                            email=f"{api_client.client_id}@service.mcpnexus.local",
                            name=api_client.name,
                            role=api_client.role_name,
                            organization_id=str(ws.organization_id),
                            workspace_id=str(ws.id),
                            permissions=allowed_perms,
                            auth_type="api_client",
                        )

        if principal is None:
            body = json.dumps(
                {"code": "UNAUTHORIZED", "message": "Valid Bearer token or API client credentials required for /mcp"}
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode("ascii"))],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        p_tok = gateway_principal_ctx.set(principal)
        c_tok = correlation_id_ctx.set(corr_id)
        try:
            await self.session_manager.handle_request(scope, receive, send)
        finally:
            correlation_id_ctx.reset(c_tok)
            gateway_principal_ctx.reset(p_tok)


def create_gateway_asgi() -> tuple[StreamableHTTPSessionManager, AuthenticatedGatewayASGI]:
    manager = StreamableHTTPSessionManager(app=gateway_server, stateless=True, json_response=True)
    return manager, AuthenticatedGatewayASGI(manager)
