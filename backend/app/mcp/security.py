import hashlib
import ipaddress
import os
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import jwt

from app.core.config import Settings, get_settings

SEP986_INVALID_RE = re.compile(r"[^A-Za-z0-9._-]")
SHELL_METACHAR_RE = re.compile(r"[;&|`$><\n\r]")
FORBIDDEN_EXECUTABLES = {"sh", "bash", "zsh", "dash", "fish", "cmd", "cmd.exe", "powershell", "pwsh"}
FORBIDDEN_STDIO_ENV_KEYS = {"LD_PRELOAD", "LD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES", "DYLD_LIBRARY_PATH"}


def make_namespaced_tool_name(namespace: str, tool_name: str) -> str:
    raw = f"{namespace}.{tool_name}"
    sanitized = SEP986_INVALID_RE.sub("_", raw)
    if len(sanitized) <= 128:
        return sanitized
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    return f"{sanitized[:119]}.{digest}"


def _check_ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, host: str, cfg: Settings) -> None:
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        raise ValueError(f"Blocked link-local/multicast/unspecified IP address: {host} ({ip})")
    if ip.is_private or ip.is_loopback or ip.is_reserved:
        allowed_hosts = {h.lower() for h in cfg.mcp_allowed_http_hosts}
        if not (cfg.mcp_allow_local_http_upstreams and (host in allowed_hosts or str(ip) in allowed_hosts)):
            raise ValueError(f"Private/loopback IP '{host}' ({ip}) is blocked by SSRF policy.")


def validate_upstream_http_url(url: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported HTTP scheme '{parsed.scheme}'. Only http/https are permitted.")
    if cfg.app_env == "production" and parsed.scheme != "https":
        raise ValueError("Production remote MCP HTTP connections must use HTTPS.")
    if parsed.username or parsed.password:
        raise ValueError("URL credentials/userinfo in upstream MCP URLs are prohibited.")
    if not parsed.hostname:
        raise ValueError("HTTP endpoint URL must contain a valid hostname.")

    host = parsed.hostname.lower()
    if host in {"169.254.169.254", "metadata.google.internal", "metadata.goog"}:
        raise ValueError("Access to cloud metadata endpoints is blocked by SSRF policy.")

    try:
        ip = ipaddress.ip_address(host)
        _check_ip_allowed(ip, host, cfg)
        return url.strip()
    except ValueError as exc:
        if "Blocked" in str(exc) or "SSRF" in str(exc):
            raise

    allowed_hosts = {h.lower() for h in cfg.mcp_allowed_http_hosts}
    if allowed_hosts and host not in allowed_hosts and not host.endswith(".internal"):
        raise ValueError(f"Upstream host '{host}' is not in MCP_ALLOWED_HTTP_HOSTS.")

    # DNS rebinding check: resolve hostname and inspect every returned IP
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        for info in infos:
            addr_raw = str(info[4][0]).split("%")[0]
            try:
                resolved_ip = ipaddress.ip_address(addr_raw)
                _check_ip_allowed(resolved_ip, host, cfg)
            except ValueError as ip_exc:
                if "Blocked" in str(ip_exc) or "SSRF" in str(ip_exc):
                    raise
    except socket.gaierror:
        # Unresolvable internal names are rejected unless explicitly allowlisted
        if host not in allowed_hosts and not host.endswith(".internal"):
            raise ValueError(f"Unable to resolve upstream MCP host '{host}' safely.") from None

    return url.strip()


def validate_stdio_command(
    command: str,
    args: list[str],
    cwd: str | None = None,
    env_vars: dict[str, str] | None = None,
    settings: Settings | None = None,
) -> None:
    cfg = settings or get_settings()
    cmd_clean = command.strip()
    if not cmd_clean:
        raise ValueError("STDIO executable command cannot be empty.")
    if SHELL_METACHAR_RE.search(cmd_clean):
        raise ValueError("STDIO command contains forbidden shell metacharacters.")

    exe_name = Path(cmd_clean).name.lower()
    if exe_name in FORBIDDEN_EXECUTABLES:
        raise ValueError(f"Direct shell execution ('{exe_name}') is prohibited for STDIO MCP servers.")

    allowed = {c.lower() for c in cfg.mcp_allowed_stdio_commands}
    is_venv_python = exe_name.startswith("python") and ".venv" in cmd_clean
    if exe_name not in allowed and not is_venv_python:
        raise ValueError(f"Executable '{exe_name}' is not in MCP_ALLOWED_STDIO_COMMANDS.")

    for arg in args:
        if SHELL_METACHAR_RE.search(arg):
            raise ValueError("STDIO argument contains forbidden shell metacharacters.")
        if "../" in arg or "..\\" in arg:
            raise ValueError("STDIO argument contains forbidden path traversal ('..').")

    if cwd:
        if ".." in Path(cwd).parts:
            raise ValueError("STDIO working directory contains forbidden path traversal.")
        if not os.path.isdir(cwd):
            raise ValueError(f"STDIO working directory does not exist: {cwd}")

    if env_vars:
        for key in env_vars:
            if key.upper() in FORBIDDEN_STDIO_ENV_KEYS:
                raise ValueError(f"STDIO environment variable '{key}' is forbidden by loader isolation policy.")


def validate_oauth_resource_token(
    token: str,
    *,
    expected_issuer: str,
    expected_audience: str,
    expected_resource: str | None = None,
    required_scopes: list[str] | None = None,
    signing_secret: str | None = None,
) -> dict[str, Any]:
    """Validates OAuth bearer token claims (issuer, audience, expiry, scopes, and MCP resource binding)."""
    decode_options: dict[str, Any] = {"verify_signature": signing_secret is not None, "verify_exp": True}
    claims = jwt.decode(
        token,
        key=signing_secret or "",
        algorithms=["HS256", "RS256"],
        audience=expected_audience,
        issuer=expected_issuer,
        options=decode_options,  # type: ignore[arg-type]
    )
    if expected_resource and claims.get("resource") and claims.get("resource") != expected_resource:
        raise ValueError(f"Token resource mismatch: expected '{expected_resource}', got '{claims.get('resource')}'")
    if required_scopes:
        raw_scope = str(claims.get("scope", ""))
        token_scopes = set(raw_scope.split()) | set(claims.get("scp") or [])
        missing = [s for s in required_scopes if s not in token_scopes]
        if missing:
            raise ValueError(f"Token missing required OAuth scopes: {', '.join(missing)}")
    return dict(claims)
