import json
import time
import uuid
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.security import decrypt_secret, encrypt_secret, mask_secret_preview
from app.db.base import delete_many_docs, find_many, find_one, insert_doc, save_doc
from app.db.session import MongoDatabase
from app.models.identity import AtlassianOAuthClientConfig, UserOAuthConnection
from app.models.mcp import McpServer

ATLASSIAN_AUTH_ENDPOINT = "https://auth.atlassian.com/authorize"
ATLASSIAN_TOKEN_ENDPOINT = "https://auth.atlassian.com/oauth/token"
ATLASSIAN_RESOURCES_ENDPOINT = "https://api.atlassian.com/oauth/token/accessible-resources"
DEFAULT_JIRA_SCOPES = [
    "read:jira-work",
    "write:jira-work",
    "read:jira-user",
    "offline_access",
]


async def get_or_bootstrap_atlassian_client(
    db: MongoDatabase,
    workspace_id: uuid.UUID,
    settings: Settings | None = None,
) -> AtlassianOAuthClientConfig | None:
    cfg = settings or get_settings()
    existing = await find_one(db, AtlassianOAuthClientConfig, {"workspace_id": workspace_id})
    if existing is not None:
        return existing

    client_id = cfg.atlassian_oauth_client_id.strip()
    client_secret = cfg.atlassian_oauth_client_secret.strip()
    redirect_uri = cfg.atlassian_oauth_redirect_uri.strip() or "http://localhost:5173/auth/atlassian/callback"
    if not client_id or not client_secret:
        return None

    created = AtlassianOAuthClientConfig(
        workspace_id=workspace_id,
        client_id=client_id,
        encrypted_client_secret=encrypt_secret(client_secret, cfg),
        redirect_uri=redirect_uri,
        configured_by="System Bootstrap",
    )
    await insert_doc(db, created)
    return created


async def upsert_atlassian_client_config(
    db: MongoDatabase,
    workspace_id: uuid.UUID,
    *,
    client_id: str,
    client_secret: str | None,
    redirect_uri: str | None = None,
    configured_by: str = "Administrator",
    settings: Settings | None = None,
) -> AtlassianOAuthClientConfig:
    cfg = settings or get_settings()
    existing = await find_one(db, AtlassianOAuthClientConfig, {"workspace_id": workspace_id})
    effective_redirect = (
        redirect_uri.strip()
        if redirect_uri and redirect_uri.strip()
        else (existing.redirect_uri if existing else cfg.atlassian_oauth_redirect_uri)
    )
    if existing is None:
        if not client_secret or not client_secret.strip():
            raise AppError("MISSING_CLIENT_SECRET", "Atlassian OAuth client_secret is required", status_code=422)
        doc = AtlassianOAuthClientConfig(
            workspace_id=workspace_id,
            client_id=client_id.strip(),
            encrypted_client_secret=encrypt_secret(client_secret.strip(), cfg),
            redirect_uri=effective_redirect,
            configured_by=configured_by,
        )
        await insert_doc(db, doc)
        return doc

    existing.client_id = client_id.strip()
    if client_secret and client_secret.strip():
        existing.encrypted_client_secret = encrypt_secret(client_secret.strip(), cfg)
    existing.redirect_uri = effective_redirect
    existing.configured_by = configured_by
    await save_doc(db, existing)
    return existing


def is_per_user_atlassian_server(server: McpServer) -> bool:
    auth_cfg = server.auth_config or {}
    return auth_cfg.get("mode") == "per_user_oauth" and auth_cfg.get("provider") == "atlassian"


def get_atlassian_server_required_scopes(server: McpServer) -> list[str]:
    auth_cfg = server.auth_config or {}
    raw_scopes = [str(s).strip() for s in (auth_cfg.get("scopes") or []) if str(s).strip()]
    scopes = list(raw_scopes or DEFAULT_JIRA_SCOPES)
    if "offline_access" not in scopes:
        scopes.append("offline_access")
    return scopes


async def list_atlassian_oauth_servers(db: MongoDatabase, workspace_id: uuid.UUID) -> list[McpServer]:
    servers = await find_many(db, McpServer, {"workspace_id": workspace_id, "enabled": True}, sort=[("name", 1)])
    return [srv for srv in servers if is_per_user_atlassian_server(srv)]


def build_atlassian_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    scopes: list[str],
    state: str,
) -> str:
    merged_scopes: list[str] = []
    for scope in [*scopes, "offline_access"]:
        if scope and scope not in merged_scopes:
            merged_scopes.append(scope)
    params = {
        "audience": "api.atlassian.com",
        "client_id": client_id,
        "scope": " ".join(merged_scopes),
        "redirect_uri": redirect_uri,
        "state": state,
        "response_type": "code",
        "prompt": "consent",
    }
    return f"{ATLASSIAN_AUTH_ENDPOINT}?{urlencode(params)}"


async def exchange_atlassian_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            ATLASSIAN_TOKEN_ENDPOINT,
            json={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
    if resp.status_code != 200:
        detail = resp.text
        try:
            err_json = resp.json()
            detail = err_json.get("error_description") or err_json.get("error") or detail
        except Exception:
            pass
        raise AppError(
            "ATLASSIAN_OAUTH_EXCHANGE_FAILED",
            f"Atlassian token exchange failed: {detail}",
            status_code=401,
        )
    return dict(resp.json())


async def fetch_atlassian_accessible_resources(access_token: str) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            ATLASSIAN_RESOURCES_ENDPOINT,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        )
    if resp.status_code != 200:
        raise AppError(
            "ATLASSIAN_RESOURCES_FAILED",
            "Unable to retrieve accessible Jira Cloud sites for this user.",
            status_code=401,
        )
    data = resp.json()
    return [dict(item) for item in data] if isinstance(data, list) else []


async def fetch_jira_myself(access_token: str, cloud_id: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/myself",
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        )
    if resp.status_code != 200:
        return {}
    return dict(resp.json())


async def refresh_atlassian_access_token(
    *,
    refresh_token: str,
    client_id: str,
    client_secret: str,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            ATLASSIAN_TOKEN_ENDPOINT,
            json={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
            },
        )
    if resp.status_code != 200:
        raise AppError(
            "ATLASSIAN_TOKEN_REFRESH_FAILED",
            "Your Jira / Atlassian authorization expired or was revoked. Please click 'Authorize with Jira' again.",
            status_code=401,
        )
    return dict(resp.json())


async def upsert_user_atlassian_connection(
    db: MongoDatabase,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    account_id: str,
    email: str,
    display_name: str,
    cloud_id: str,
    site_url: str,
    site_name: str,
    token_response: dict[str, Any],
    settings: Settings | None = None,
) -> UserOAuthConnection:
    cfg = settings or get_settings()
    existing = await find_one(
        db,
        UserOAuthConnection,
        {"workspace_id": workspace_id, "user_id": user_id, "provider": "atlassian"},
    )
    prev_tokens: dict[str, Any] = {}
    if existing is not None:
        try:
            prev_tokens = json.loads(decrypt_secret(existing.encrypted_tokens, cfg))
        except Exception:
            prev_tokens = {}

    expires_in = int(token_response.get("expires_in", 3600))
    expiry_date = int((time.time() + expires_in) * 1000)
    scope_str = str(token_response.get("scope") or prev_tokens.get("scope") or "")
    scopes = [s for s in scope_str.split() if s]

    merged_tokens = {
        "access_token": str(token_response.get("access_token") or prev_tokens.get("access_token") or ""),
        "refresh_token": str(token_response.get("refresh_token") or prev_tokens.get("refresh_token") or ""),
        "token_type": str(token_response.get("token_type") or prev_tokens.get("token_type") or "Bearer"),
        "scope": " ".join(scopes),
        "expiry_date": expiry_date,
    }
    encrypted = encrypt_secret(json.dumps(merged_tokens), cfg)
    meta = {
        "cloud_id": cloud_id,
        "site_url": site_url,
        "site_name": site_name,
        "account_id": account_id,
        "display_name": display_name,
    }

    if existing is None:
        conn = UserOAuthConnection(
            workspace_id=workspace_id,
            user_id=user_id,
            provider="atlassian",
            provider_sub=account_id or cloud_id,
            provider_email=email.strip().lower(),
            granted_scopes=scopes,
            encrypted_tokens=encrypted,
            status="connected",
            metadata_json=meta,
        )
        await insert_doc(db, conn)
        return conn

    existing.provider_sub = account_id or cloud_id
    existing.provider_email = email.strip().lower()
    existing.granted_scopes = scopes
    existing.encrypted_tokens = encrypted
    existing.status = "connected"
    existing.metadata_json = meta
    await save_doc(db, existing)
    return existing


async def disconnect_user_atlassian(
    db: MongoDatabase,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    await delete_many_docs(
        db,
        UserOAuthConnection,
        {"workspace_id": workspace_id, "user_id": user_id, "provider": "atlassian"},
    )


async def resolve_atlassian_user_stdio_env(
    db: MongoDatabase,
    server: McpServer,
    user_id: uuid.UUID | None,
    *,
    require_user_auth: bool = True,
    settings: Settings | None = None,
) -> dict[str, str]:
    cfg = settings or get_settings()
    if user_id is None:
        if require_user_auth:
            raise AppError(
                "ATLASSIAN_ACCOUNT_NOT_CONNECTED",
                "Please sign in and authorize your own Jira (Atlassian) account before running Jira tools.",
                status_code=403,
            )
        return {}

    oauth_cfg = await get_or_bootstrap_atlassian_client(db, server.workspace_id, cfg)
    if oauth_cfg is None:
        raise AppError(
            "ATLASSIAN_OAUTH_NOT_CONFIGURED",
            "Administrator has not configured Atlassian (Jira) OAuth credentials for this workspace yet.",
            status_code=412,
        )

    conn = await find_one(
        db,
        UserOAuthConnection,
        {"workspace_id": server.workspace_id, "user_id": user_id, "provider": "atlassian", "status": "connected"},
    )
    if conn is None:
        raise AppError(
            "ATLASSIAN_ACCOUNT_NOT_CONNECTED",
            f"Your personal Jira account is not connected for '{server.name}'. Click 'Authorize with Jira' first.",
            status_code=403,
        )

    required_scopes = [s for s in get_atlassian_server_required_scopes(server) if s != "offline_access"]
    granted_set = set(conn.granted_scopes or [])
    if any(s not in granted_set for s in required_scopes):
        raise AppError(
            "ATLASSIAN_SCOPE_MISSING",
            f"Your Jira authorization is missing required scopes for '{server.name}'. Reconnect Jira in My Apps.",
            status_code=403,
        )

    tokens = json.loads(decrypt_secret(conn.encrypted_tokens, cfg))
    now_ms = int(time.time() * 1000)
    expiry_ms = int(tokens.get("expiry_date") or 0)
    if tokens.get("refresh_token") and expiry_ms <= now_ms + 120_000:
        client_secret = decrypt_secret(oauth_cfg.encrypted_client_secret, cfg)
        refreshed = await refresh_atlassian_access_token(
            refresh_token=str(tokens["refresh_token"]),
            client_id=oauth_cfg.client_id,
            client_secret=client_secret,
        )
        tokens["access_token"] = str(refreshed.get("access_token") or tokens.get("access_token") or "")
        if refreshed.get("refresh_token"):
            tokens["refresh_token"] = str(refreshed["refresh_token"])
        tokens["expiry_date"] = int((time.time() + int(refreshed.get("expires_in", 3600))) * 1000)
        if refreshed.get("scope"):
            tokens["scope"] = str(refreshed["scope"])
            conn.granted_scopes = [s for s in tokens["scope"].split() if s]
        conn.encrypted_tokens = encrypt_secret(json.dumps(tokens), cfg)
        await save_doc(db, conn)

    meta = conn.metadata_json or {}
    cloud_id = str(meta.get("cloud_id", "")).strip()
    site_url = str(meta.get("site_url", "")).strip()
    if not cloud_id:
        raise AppError(
            "ATLASSIAN_SITE_MISSING",
            "No accessible Jira Cloud site was found on your Atlassian authorization. Reconnect Jira.",
            status_code=403,
        )

    return {
        "ATLASSIAN_ACCESS_TOKEN": str(tokens.get("access_token", "")),
        "ATLASSIAN_CLOUD_ID": cloud_id,
        "ATLASSIAN_SITE_URL": site_url,
    }


def mask_atlassian_client_config(cfg_doc: AtlassianOAuthClientConfig | None, fallback_redirect: str) -> dict[str, Any]:
    if cfg_doc is None:
        return {
            "configured": False,
            "clientId": "",
            "clientSecretPreview": "",
            "redirectUri": fallback_redirect,
        }
    try:
        secret_preview = mask_secret_preview(decrypt_secret(cfg_doc.encrypted_client_secret))
    except Exception:
        secret_preview = "••••••••"
    return {
        "configured": True,
        "clientId": cfg_doc.client_id,
        "clientSecretPreview": secret_preview,
        "redirectUri": cfg_doc.redirect_uri,
    }
