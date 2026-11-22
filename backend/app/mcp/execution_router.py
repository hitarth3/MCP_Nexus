import json
import time
import uuid
from datetime import timedelta
from typing import Any

import httpx
import jsonschema
from mcp import types
from mcp.shared.exceptions import McpError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger, redact_sensitive
from app.db.base import find_many, find_one, save_doc
from app.db.session import MongoDatabase
from app.mcp.client_manager import mcp_client_manager
from app.mcp.transports import open_mcp_session
from app.models.mcp import McpServer, McpTool, ServerConnectionMetadata, ToolSchemaVersion

logger = get_logger(__name__)


def _extract_timeout_or_mcp_error(exc: BaseException) -> tuple[bool, str]:
    if isinstance(exc, TimeoutError):
        return True, "Tool execution timed out"
    if isinstance(exc, McpError):
        is_to = exc.error.code == 408 or "timed out" in exc.error.message.lower()
        return is_to, f"MCP {'timeout' if is_to else 'protocol error'} ({exc.error.code}): {exc.error.message}"
    if isinstance(exc, BaseExceptionGroup):
        for sub in exc.exceptions:
            is_to, msg = _extract_timeout_or_mcp_error(sub)
            if is_to:
                return True, msg
    return False, str(exc)


class RoutedExecutionOutcome:
    def __init__(
        self,
        *,
        success: bool,
        duration_ms: int,
        output: dict[str, Any] | None = None,
        error_message: str | None = None,
        error_category: str | None = None,
        routed_server: McpServer | None = None,
        request_payload: dict[str, Any] | None = None,
        response_payload: dict[str, Any] | None = None,
        status_code: int = 200,
    ) -> None:
        self.success = success
        self.duration_ms = duration_ms
        self.output = output
        self.error_message = error_message
        self.error_category = error_category
        self.routed_server = routed_server
        self.request_payload = request_payload or {}
        self.response_payload = response_payload or {}
        self.status_code = status_code


def normalize_content_blocks(result: types.CallToolResult, max_bytes: int) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    for item in result.content:
        if isinstance(item, types.TextContent):
            blocks.append({"type": "text", "text": item.text})
        elif isinstance(item, types.ImageContent):
            blocks.append({"type": "image", "mimeType": item.mimeType, "data": item.data[:2048]})
        elif isinstance(item, types.EmbeddedResource):
            res_obj = item.resource
            if isinstance(res_obj, types.TextResourceContents):
                blocks.append(
                    {
                        "type": "resource",
                        "uri": str(res_obj.uri),
                        "mimeType": res_obj.mimeType,
                        "text": res_obj.text,
                    }
                )
            else:
                blocks.append(
                    {
                        "type": "resource",
                        "uri": str(res_obj.uri),
                        "mimeType": res_obj.mimeType,
                        "blobBytes": len(res_obj.blob),
                    }
                )
        elif hasattr(types, "ResourceLink") and isinstance(item, types.ResourceLink):
            blocks.append(
                {
                    "type": "resource_link",
                    "uri": str(item.uri),
                    "name": item.name,
                    "mimeType": item.mimeType,
                }
            )
        else:
            blocks.append(item.model_dump(mode="json"))

    normalized: dict[str, Any] = {
        "isError": bool(result.isError),
        "content": blocks,
    }
    if result.structuredContent is not None:
        normalized["structuredContent"] = result.structuredContent

    serialized = json.dumps(normalized, default=str)
    if len(serialized.encode("utf-8")) > max_bytes:
        normalized = {
            "isError": bool(result.isError),
            "truncated": True,
            "originalBytes": len(serialized.encode("utf-8")),
            "maxAllowedBytes": max_bytes,
            "content": blocks[:2],
        }
    return redact_sensitive(normalized)  # type: ignore[no-any-return]


async def select_routable_replicas(
    db: MongoDatabase, primary_server: McpServer, tool: McpTool
) -> list[McpServer]:
    """Deterministic routing with explicit replica-group failover ONLY for safe read/idempotent tools."""
    is_safe_failover = tool.operation_type == "read" or bool((tool.annotations or {}).get("idempotentHint"))
    if not primary_server.replica_group or not is_safe_failover:
        return [primary_server]

    candidates = await find_many(
        db,
        McpServer,
        {
            "workspace_id": primary_server.workspace_id,
            "replica_group": primary_server.replica_group,
            "enabled": True,
        },
        sort=[("routing_priority", 1)],
    )

    ordered: list[McpServer] = []
    for srv in candidates:
        allowed, _ = mcp_client_manager.check_circuit_allows(str(srv.id))
        if allowed and srv.status != "disconnected":
            ordered.append(srv)
    return ordered or [primary_server]


async def execute_routed_tool(
    db: MongoDatabase,
    *,
    server: McpServer,
    tool: McpTool,
    arguments: dict[str, Any],
    timeout_ms: int,
    user_id: uuid.UUID | None = None,
) -> RoutedExecutionOutcome:
    settings = get_settings()
    started = time.perf_counter()

    # 1. JSON Schema input validation against latest ToolSchemaVersion
    schema_ver = await find_one(
        db, ToolSchemaVersion, {"tool_id": tool.id}, sort=[("version", -1)]
    )
    if schema_ver and schema_ver.input_schema:
        try:
            jsonschema.validate(instance=arguments, schema=schema_ver.input_schema)
        except jsonschema.ValidationError as exc:
            return RoutedExecutionOutcome(
                success=False,
                duration_ms=max(1, int((time.perf_counter() - started) * 1000)),
                error_message=f"Input schema validation error: {exc.message}",
                error_category="validation_error",
                routed_server=server,
                status_code=422,
            )

    replicas = await select_routable_replicas(db, server, tool)
    last_outcome: RoutedExecutionOutcome | None = None

    for target_srv in replicas:
        sid = str(target_srv.id)
        allowed, circuit_msg = mcp_client_manager.check_circuit_allows(sid)
        if not allowed:
            last_outcome = RoutedExecutionOutcome(
                success=False,
                duration_ms=max(1, int((time.perf_counter() - started) * 1000)),
                error_message=circuit_msg,
                error_category="transport_error",
                routed_server=target_srv,
                status_code=503,
            )
            continue

        sem = mcp_client_manager.get_semaphore(sid, target_srv.max_concurrency)
        async with sem:
            try:
                env_vars, headers = await mcp_client_manager.resolve_server_credentials(
                    db, target_srv, user_id=user_id, require_user_auth=True
                )
            except AppError as exc:
                return RoutedExecutionOutcome(
                    success=False,
                    duration_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    error_message=exc.message,
                    error_category="auth_error",
                    routed_server=target_srv,
                    status_code=exc.status_code,
                )
            req_payload = {
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {"name": tool.name, "arguments": redact_sensitive(arguments)},
            }
            try:
                async with open_mcp_session(
                    transport=target_srv.transport,
                    stdio_config=target_srv.stdio_config,
                    http_config=target_srv.http_config,
                    resolved_env=env_vars,
                    resolved_headers=headers,
                    timeout_seconds=timeout_ms / 1000.0,
                ) as opened:
                    result = await opened.session.call_tool(
                        tool.name,
                        arguments=arguments,
                        read_timeout_seconds=timedelta(milliseconds=timeout_ms),
                    )
                elapsed = max(1, int((time.perf_counter() - started) * 1000))

                # Validate structured output against declared outputSchema if present
                if schema_ver and schema_ver.output_schema and not result.isError:
                    if result.structuredContent is None:
                        return RoutedExecutionOutcome(
                            success=False,
                            duration_ms=elapsed,
                            error_message="Output schema violation: structuredContent missing when outputSchema declared",
                            error_category="validation_error",
                            routed_server=target_srv,
                            request_payload=req_payload,
                            status_code=502,
                        )
                    try:
                        jsonschema.validate(instance=result.structuredContent, schema=schema_ver.output_schema)
                    except jsonschema.ValidationError as exc:
                        return RoutedExecutionOutcome(
                            success=False,
                            duration_ms=elapsed,
                            error_message=f"Output schema validation failed: {exc.message}",
                            error_category="validation_error",
                            routed_server=target_srv,
                            request_payload=req_payload,
                            status_code=502,
                        )

                normalized = normalize_content_blocks(result, settings.mcp_max_output_bytes)
                mcp_client_manager.record_success(sid, phase="healthy")
                await _update_server_meta(db, target_srv.id, elapsed, circuit="closed", failures=0)

                if result.isError:
                    first_txt = next(
                        (b.get("text") for b in normalized.get("content", []) if b.get("type") == "text"),
                        "Tool returned an execution error",
                    )
                    return RoutedExecutionOutcome(
                        success=False,
                        duration_ms=elapsed,
                        output=normalized,
                        error_message=str(first_txt),
                        error_category="tool_error",
                        routed_server=target_srv,
                        request_payload=req_payload,
                        response_payload={"jsonrpc": "2.0", "result": normalized},
                        status_code=200,
                    )

                return RoutedExecutionOutcome(
                    success=True,
                    duration_ms=elapsed,
                    output=normalized,
                    routed_server=target_srv,
                    request_payload=req_payload,
                    response_payload={"jsonrpc": "2.0", "result": normalized},
                    status_code=200,
                )

            except TimeoutError:
                elapsed = max(1, int((time.perf_counter() - started) * 1000))
                circuit = mcp_client_manager.record_failure(sid, "Upstream MCP call timed out", phase="degraded")
                await _update_server_meta(db, target_srv.id, None, circuit=circuit.state, failures=circuit.consecutive_failures)
                last_outcome = RoutedExecutionOutcome(
                    success=False,
                    duration_ms=elapsed,
                    error_message=f"Tool execution timed out after {timeout_ms}ms",
                    error_category="timeout_error",
                    routed_server=target_srv,
                    request_payload=req_payload,
                    status_code=504,
                )
            except McpError as exc:
                elapsed = max(1, int((time.perf_counter() - started) * 1000))
                is_timeout = exc.error.code == 408 or "timed out" in exc.error.message.lower()
                return RoutedExecutionOutcome(
                    success=False,
                    duration_ms=elapsed,
                    error_message=f"MCP {'timeout' if is_timeout else 'protocol error'} ({exc.error.code}): {exc.error.message}",
                    error_category="timeout_error" if is_timeout else "protocol_error",
                    routed_server=target_srv,
                    request_payload=req_payload,
                    response_payload={"jsonrpc": "2.0", "error": {"code": exc.error.code, "message": exc.error.message}},
                    status_code=504 if is_timeout else 502,
                )
            except httpx.HTTPStatusError as exc:
                elapsed = max(1, int((time.perf_counter() - started) * 1000))
                cat = "auth_error" if exc.response.status_code in {401, 403} else "transport_error"
                last_outcome = RoutedExecutionOutcome(
                    success=False,
                    duration_ms=elapsed,
                    error_message=f"Upstream HTTP {exc.response.status_code}: {exc.response.reason_phrase}",
                    error_category=cat,
                    routed_server=target_srv,
                    request_payload=req_payload,
                    status_code=exc.response.status_code,
                )
                if cat == "auth_error":
                    break
            except Exception as exc:
                elapsed = max(1, int((time.perf_counter() - started) * 1000))
                is_timeout, detail_msg = _extract_timeout_or_mcp_error(exc)
                if is_timeout:
                    circuit = mcp_client_manager.record_failure(sid, detail_msg, phase="degraded")
                    await _update_server_meta(db, target_srv.id, None, circuit=circuit.state, failures=circuit.consecutive_failures)
                    last_outcome = RoutedExecutionOutcome(
                        success=False,
                        duration_ms=elapsed,
                        error_message=f"Tool execution timed out after {timeout_ms}ms: {detail_msg}",
                        error_category="timeout_error",
                        routed_server=target_srv,
                        request_payload=req_payload,
                        status_code=504,
                    )
                else:
                    circuit = mcp_client_manager.record_failure(sid, detail_msg, phase="disconnected")
                    await _update_server_meta(db, target_srv.id, None, circuit=circuit.state, failures=circuit.consecutive_failures)
                    last_outcome = RoutedExecutionOutcome(
                        success=False,
                        duration_ms=elapsed,
                        error_message=f"Transport failure: {detail_msg}",
                        error_category="transport_error",
                        routed_server=target_srv,
                        request_payload=req_payload,
                        status_code=502,
                    )

    return last_outcome or RoutedExecutionOutcome(
        success=False,
        duration_ms=max(1, int((time.perf_counter() - started) * 1000)),
        error_message="No healthy upstream servers available",
        error_category="transport_error",
        routed_server=server,
        status_code=503,
    )


async def _update_server_meta(
    db: MongoDatabase, server_id: Any, latency_ms: int | None, *, circuit: str, failures: int
) -> None:
    meta = await find_one(db, ServerConnectionMetadata, {"server_id": server_id})
    if meta:
        if latency_ms is not None:
            meta.latency_ms = latency_ms
        meta.circuit_state = circuit
        meta.consecutive_failures = failures
        await save_doc(db, meta)
