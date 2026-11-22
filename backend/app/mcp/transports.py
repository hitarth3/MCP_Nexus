import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, TextIO

import httpx
from mcp import ClientSession, types
from mcp.client.sse import sse_client
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.version import SUPPORTED_PROTOCOL_VERSIONS

from app.core.config import get_settings
from app.core.logging import get_logger
from app.mcp.security import FORBIDDEN_STDIO_ENV_KEYS, validate_stdio_command, validate_upstream_http_url

logger = get_logger(__name__)

SUPPORTED_PROTOCOL_REVISIONS: list[str] = list(SUPPORTED_PROTOCOL_VERSIONS)
LATEST_PROTOCOL_REVISION: str = types.LATEST_PROTOCOL_VERSION
LEGACY_INIT_REQUIRED_REVISIONS: set[str] = {"2024-11-05", "2025-03-26"}


@dataclass
class OpenedMCPSession:
    session: ClientSession
    init_result: types.InitializeResult
    negotiated_protocol: str
    stderr_file: TextIO | None = None


@asynccontextmanager
async def open_mcp_session(
    *,
    transport: str,
    stdio_config: dict[str, Any] | None = None,
    http_config: dict[str, Any] | None = None,
    resolved_env: dict[str, str] | None = None,
    resolved_headers: dict[str, str] | None = None,
    timeout_seconds: float = 15.0,
) -> AsyncIterator[OpenedMCPSession]:
    """Open an official MCP SDK ClientSession using STDIO, Streamable HTTP, or legacy SSE."""
    settings = get_settings()

    if transport == "stdio":
        if not stdio_config:
            raise ValueError("Missing stdio_config for STDIO transport")
        command = str(stdio_config.get("command", "")).strip()
        args = [str(a) for a in (stdio_config.get("args") or [])]
        cwd = stdio_config.get("cwd")
        validate_stdio_command(command, args, cwd=cwd, env_vars=resolved_env, settings=settings)

        # Build isolated environment without leaking backend secrets or dynamic linker overrides
        safe_env: dict[str, str] = {}
        for k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "PYTHONPATH", "VIRTUAL_ENV"):
            if k in os.environ:
                safe_env[k] = os.environ[k]
        if resolved_env:
            for k, v in resolved_env.items():
                if k.upper() not in FORBIDDEN_STDIO_ENV_KEYS:
                    safe_env[k] = v

        params = StdioServerParameters(command=command, args=args, env=safe_env, cwd=cwd)
        # os.devnull provides a real OS file descriptor for subprocess stderr isolation without blocking
        with open(os.devnull, "w", encoding="utf-8") as stderr_file:  # noqa: ASYNC230
            async with stdio_client(params, errlog=stderr_file) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    init_res = await session.initialize()
                    yield OpenedMCPSession(
                        session=session,
                        init_result=init_res,
                        negotiated_protocol=str(init_res.protocolVersion),
                        stderr_file=None,
                    )
        return

    if transport in {"streamable_http", "sse"}:
        if not http_config:
            raise ValueError(f"Missing http_config for {transport} transport")
        url = validate_upstream_http_url(str(http_config.get("endpointUrl", "")), settings=settings)
        timeout_ms = int(http_config.get("timeoutMs", int(timeout_seconds * 1000)))
        effective_timeout = httpx.Timeout(timeout_ms / 1000.0)
        headers = dict(http_config.get("headers") or {})
        if resolved_headers:
            headers.update(resolved_headers)

        async with httpx.AsyncClient(
            headers=headers,
            timeout=effective_timeout,
            follow_redirects=False,  # SSRF redirect protection
        ) as http_client:
            if transport == "sse":
                logger.info("opening_legacy_sse_mcp_client", url=url)
                async with sse_client(url, timeout=timeout_ms / 1000.0) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        init_res = await session.initialize()
                        yield OpenedMCPSession(
                            session=session,
                            init_result=init_res,
                            negotiated_protocol=str(init_res.protocolVersion),
                        )
            else:
                async with streamable_http_client(url, http_client=http_client) as (read_stream, write_stream, _):
                    async with ClientSession(read_stream, write_stream) as session:
                        init_res = await session.initialize()
                        yield OpenedMCPSession(
                            session=session,
                            init_result=init_res,
                            negotiated_protocol=str(init_res.protocolVersion),
                        )
        return

    raise ValueError(f"Unsupported MCP transport: {transport}")
