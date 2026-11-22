import asyncio
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from mcp import types
from mcp.shared.exceptions import McpError

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.db.base import find_one
from app.db.session import MongoDatabase
from app.mcp.interfaces import ConnectionTestResult
from app.mcp.transports import OpenedMCPSession, open_mcp_session
from app.models.mcp import McpServer, ServerCredential
from app.services.atlassian_oauth import is_per_user_atlassian_server, resolve_atlassian_user_stdio_env
from app.services.google_oauth import is_per_user_google_server, resolve_google_user_stdio_env

logger = get_logger(__name__)


@dataclass
class CircuitState:
    state: str = "closed"  # closed | open | half_open
    consecutive_failures: int = 0
    opened_at: float = 0.0
    last_error: str | None = None
    connection_phase: str = "configured"  # configured | reachable | authenticated | healthy | degraded | disconnected | disabled
    capabilities_snapshot: dict[str, Any] = field(default_factory=dict)


class RealMCPClientManager:
    """Thread/async-safe upstream MCP client manager with per-server locks, semaphores, circuit breakers, and backoff."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._semaphores: dict[str, asyncio.Semaphore] = {}
        self._circuits: dict[str, CircuitState] = {}

    def _get_lock(self, server_id: str) -> asyncio.Lock:
        if server_id not in self._locks:
            self._locks[server_id] = asyncio.Lock()
        return self._locks[server_id]

    def get_semaphore(self, server_id: str, limit: int = 8) -> asyncio.Semaphore:
        if server_id not in self._semaphores:
            self._semaphores[server_id] = asyncio.Semaphore(max(1, limit))
        return self._semaphores[server_id]

    def get_circuit(self, server_id: str) -> CircuitState:
        if server_id not in self._circuits:
            self._circuits[server_id] = CircuitState()
        return self._circuits[server_id]

    def check_circuit_allows(self, server_id: str) -> tuple[bool, str | None]:
        cfg = get_settings()
        circuit = self.get_circuit(server_id)
        if circuit.state == "open":
            elapsed = time.monotonic() - circuit.opened_at
            if elapsed < cfg.mcp_circuit_breaker_cooldown_seconds:
                remaining = int(cfg.mcp_circuit_breaker_cooldown_seconds - elapsed)
                return False, f"Circuit breaker open after {circuit.consecutive_failures} failures (retry in {remaining}s)"
            circuit.state = "half_open"
        return True, None

    def record_success(self, server_id: str, phase: str = "healthy") -> None:
        circuit = self.get_circuit(server_id)
        circuit.state = "closed"
        circuit.consecutive_failures = 0
        circuit.last_error = None
        circuit.connection_phase = phase

    def record_failure(self, server_id: str, error: str, phase: str = "disconnected") -> CircuitState:
        cfg = get_settings()
        circuit = self.get_circuit(server_id)
        circuit.consecutive_failures += 1
        circuit.last_error = error
        circuit.connection_phase = phase
        if circuit.consecutive_failures >= cfg.mcp_circuit_breaker_threshold:
            circuit.state = "open"
            circuit.opened_at = time.monotonic()
        return circuit

    async def resolve_server_credentials(
        self,
        db: MongoDatabase,
        server: McpServer,
        *,
        user_id: uuid.UUID | None = None,
        require_user_auth: bool = True,
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Resolve scoped server or per-user OAuth credentials from encrypted DB storage or explicit env refs. Never forwards user JWTs."""
        env_vars: dict[str, str] = {}
        headers: dict[str, str] = {}

        if server.stdio_config:
            for env_key, ref_val in (server.stdio_config.get("envRefs") or {}).items():
                ref_str = str(ref_val)
                if ref_str.startswith("env:"):
                    host_var = ref_str.split(":", 1)[1]
                    if host_var in os.environ:
                        env_vars[env_key] = os.environ[host_var]
                elif ref_str.startswith("vault://"):
                    cred = await find_one(
                        db,
                        ServerCredential,
                        {"workspace_id": server.workspace_id, "reference_uri": ref_str},
                    )
                    if cred:
                        env_vars[env_key] = decrypt_secret(cred.encrypted_secret)
                else:
                    env_vars[env_key] = ref_str

        if server.http_config:
            auth_type = str(server.http_config.get("authType", "none"))
            cred_ref = server.http_config.get("credentialRef")
            if auth_type != "none" and cred_ref:
                cred = await find_one(
                    db,
                    ServerCredential,
                    {"workspace_id": server.workspace_id, "reference_uri": str(cred_ref)},
                )
                secret_val = decrypt_secret(cred.encrypted_secret) if cred else str(cred_ref)
                if auth_type == "bearer":
                    headers["Authorization"] = f"Bearer {secret_val}"
                elif auth_type == "api_key":
                    headers["X-API-Key"] = secret_val

        if is_per_user_google_server(server):
            google_env = await resolve_google_user_stdio_env(
                db,
                server,
                user_id,
                require_user_auth=require_user_auth,
            )
            env_vars.update(google_env)
        elif is_per_user_atlassian_server(server):
            atlassian_env = await resolve_atlassian_user_stdio_env(
                db,
                server,
                user_id,
                require_user_auth=require_user_auth,
            )
            env_vars.update(atlassian_env)

        return env_vars, headers

    async def probe_and_initialize(
        self,
        db: MongoDatabase,
        server: McpServer,
        *,
        retries: int = 2,
    ) -> tuple[ConnectionTestResult, dict[str, Any] | None]:
        """Connect to the upstream MCP server using the official SDK, initialize, and verify health."""
        sid = str(server.id)
        async with self._get_lock(sid):
            if not server.enabled:
                self.get_circuit(sid).connection_phase = "disabled"
                return (
                    ConnectionTestResult(
                        reachable=False,
                        latency_ms=None,
                        protocol_version=server.protocol_version,
                        message="Server is disabled",
                        is_mock_adapter=False,
                    ),
                    None,
                )

            env_vars, headers = await self.resolve_server_credentials(
                db, server, user_id=None, require_user_auth=False
            )
            last_err = "Unknown connection error"

            for attempt in range(retries + 1):
                started = time.perf_counter()
                try:
                    async with open_mcp_session(
                        transport=server.transport,
                        stdio_config=server.stdio_config,
                        http_config=server.http_config,
                        resolved_env=env_vars,
                        resolved_headers=headers,
                        timeout_seconds=15.0,
                    ) as opened:
                        caps = self._extract_capabilities(opened)
                        await opened.session.send_ping()
                        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                        self.record_success(sid, phase="healthy")
                        self.get_circuit(sid).capabilities_snapshot = caps
                        return (
                            ConnectionTestResult(
                                reachable=True,
                                latency_ms=latency_ms,
                                protocol_version=opened.negotiated_protocol,
                                message=f"Verified live MCP handshake ({server.transport}, protocol {opened.negotiated_protocol})",
                                is_mock_adapter=False,
                            ),
                            caps,
                        )
                except McpError as exc:
                    last_err = f"MCP protocol error ({exc.error.code}): {exc.error.message}"
                    break
                except Exception as exc:
                    last_err = str(exc)
                    if attempt < retries:
                        await asyncio.sleep(0.25 * (2**attempt))

            self.record_failure(sid, last_err, phase="disconnected")
            return (
                ConnectionTestResult(
                    reachable=False,
                    latency_ms=None,
                    protocol_version=server.protocol_version,
                    message=f"Connection failed: {last_err}",
                    is_mock_adapter=False,
                ),
                None,
            )

    @staticmethod
    def _extract_capabilities(opened: OpenedMCPSession) -> dict[str, Any]:
        caps: types.ServerCapabilities | None = opened.init_result.capabilities
        if not caps:
            return {}
        return caps.model_dump(exclude_none=True)


mcp_client_manager = RealMCPClientManager()
