import json
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.security import decrypt_secret, encrypt_secret, mask_secret_preview
from app.db.base import delete_many_docs, find_many, find_one, insert_doc, save_doc
from app.db.session import MongoDatabase
from app.models.identity import (
    GoogleOAuthClientConfig,
    Membership,
    Organization,
    Role,
    User,
    UserOAuthConnection,
    Workspace,
)
from app.models.mcp import McpServer

GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"
BASE_IDENTITY_SCOPES = ["openid", "email", "profile"]
DEFAULT_GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.settings.basic",
]


def _oauth_cache_root(settings: Settings | None = None) -> Path:
    cfg = settings or get_settings()
    return Path(cfg.oauth_cache_dir).expanduser()


def _write_private_json(path: Path, payload: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    os.chmod(path, 0o600)
    return str(path)


def parse_google_oauth_json(raw_json: str) -> tuple[str, str, str, str | None]:
    """Parse raw Google Cloud OAuth JSON (`web` or `installed`) into `(client_id, client_secret, project_id, redirect_uri)`."""
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise AppError("INVALID_GOOGLE_OAUTH_JSON", f"Invalid JSON payload: {exc}", status_code=422) from exc
    block = parsed.get("web") or parsed.get("installed") or parsed
    client_id = str(block.get("client_id", "")).strip()
    client_secret = str(block.get("client_secret", "")).strip()
    project_id = str(block.get("project_id", "")).strip()
    uris = block.get("redirect_uris") or []
    redirect_uri = str(uris[0]).strip() if isinstance(uris, list) and uris else None
    if not client_id or not client_secret:
        raise AppError(
            "INVALID_GOOGLE_OAUTH_JSON",
            "OAuth JSON must contain valid client_id and client_secret.",
            status_code=422,
        )
    return client_id, client_secret, project_id, redirect_uri


async def resolve_default_workspace(db: MongoDatabase, workspace_id: str | None = None) -> Workspace:
    if workspace_id:
        try:
            ws = await find_one(db, Workspace, {"id": uuid.UUID(workspace_id)})
            if ws is not None:
                return ws
        except ValueError:
            pass
    ws = await find_one(db, Workspace, {"slug": "production"})
    if ws is None:
        ws = await find_one(db, Workspace, {})
    if ws is None:
        raise AppError("WORKSPACE_NOT_FOUND", "No workspace configured", status_code=404)
    return ws


async def get_or_bootstrap_google_client(
    db: MongoDatabase,
    workspace_id: uuid.UUID,
    settings: Settings | None = None,
) -> GoogleOAuthClientConfig | None:
    cfg = settings or get_settings()
    existing = await find_one(db, GoogleOAuthClientConfig, {"workspace_id": workspace_id})
    if existing is not None:
        return existing

    client_id = cfg.google_oauth_client_id.strip()
    client_secret = cfg.google_oauth_client_secret.strip()
    project_id = ""
    redirect_uri = cfg.google_oauth_redirect_uri.strip() or "http://localhost:5173/auth/google/callback"

    if (not client_id or not client_secret) and not cfg.effective_mongodb_uri.startswith("memory://"):
        keys_path = Path(cfg.google_oauth_keys_file).expanduser()
        if keys_path.exists():
            try:
                client_id, client_secret, project_id, _ = parse_google_oauth_json(
                    keys_path.read_text(encoding="utf-8")
                )
            except AppError:
                client_id, client_secret = "", ""

    if not client_id or not client_secret:
        return None

    created = GoogleOAuthClientConfig(
        workspace_id=workspace_id,
        client_id=client_id,
        encrypted_client_secret=encrypt_secret(client_secret, cfg),
        project_id=project_id,
        redirect_uri=redirect_uri,
        configured_by="System Bootstrap",
    )
    await insert_doc(db, created)
    return created


async def upsert_google_client_config(
    db: MongoDatabase,
    workspace_id: uuid.UUID,
    *,
    client_id: str,
    client_secret: str | None,
    project_id: str = "",
    redirect_uri: str | None = None,
    configured_by: str = "Administrator",
    settings: Settings | None = None,
) -> GoogleOAuthClientConfig:
    cfg = settings or get_settings()
    existing = await find_one(db, GoogleOAuthClientConfig, {"workspace_id": workspace_id})
    effective_redirect = (
        redirect_uri.strip()
        if redirect_uri and redirect_uri.strip()
        else (existing.redirect_uri if existing else cfg.google_oauth_redirect_uri)
    )
    if existing is None:
        if not client_secret or not client_secret.strip():
            raise AppError("MISSING_CLIENT_SECRET", "Google OAuth client_secret is required", status_code=422)
        doc = GoogleOAuthClientConfig(
            workspace_id=workspace_id,
            client_id=client_id.strip(),
            encrypted_client_secret=encrypt_secret(client_secret.strip(), cfg),
            project_id=project_id.strip(),
            redirect_uri=effective_redirect,
            configured_by=configured_by,
        )
        await insert_doc(db, doc)
        return doc

    existing.client_id = client_id.strip()
    if client_secret and client_secret.strip():
        existing.encrypted_client_secret = encrypt_secret(client_secret.strip(), cfg)
    if project_id.strip():
        existing.project_id = project_id.strip()
    existing.redirect_uri = effective_redirect
    existing.configured_by = configured_by
    await save_doc(db, existing)
    return existing


def is_per_user_google_server(server: McpServer) -> bool:
    auth_cfg = server.auth_config or {}
    return auth_cfg.get("mode") == "per_user_oauth" and auth_cfg.get("provider") == "google"


def get_server_required_scopes(server: McpServer) -> list[str]:
    auth_cfg = server.auth_config or {}
    raw_scopes = [str(s).strip() for s in (auth_cfg.get("scopes") or []) if str(s).strip()]
    if raw_scopes:
        return raw_scopes
    if "gmail" in server.namespace.lower():
        return list(DEFAULT_GMAIL_SCOPES)
    return []


async def list_google_oauth_servers(db: MongoDatabase, workspace_id: uuid.UUID) -> list[McpServer]:
    servers = await find_many(db, McpServer, {"workspace_id": workspace_id, "enabled": True}, sort=[("name", 1)])
    return [srv for srv in servers if is_per_user_google_server(srv)]


def build_google_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    scopes: list[str],
    state: str,
) -> str:
    merged_scopes: list[str] = []
    for scope in [*BASE_IDENTITY_SCOPES, *scopes]:
        if scope not in merged_scopes:
            merged_scopes.append(scope)
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(merged_scopes),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_ENDPOINT}?{urlencode(params)}"


async def exchange_google_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
    if resp.status_code != 200:
        detail = resp.text
        try:
            err_json = resp.json()
            detail = err_json.get("error_description") or err_json.get("error") or detail
        except Exception:
            pass
        raise AppError("GOOGLE_OAUTH_EXCHANGE_FAILED", f"Google token exchange failed: {detail}", status_code=401)
    return dict(resp.json())


async def fetch_google_userinfo(access_token: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            GOOGLE_USERINFO_ENDPOINT,
            headers={"Authorization": f"Bearer {access_token}"},
        )
    if resp.status_code != 200:
        raise AppError("GOOGLE_USERINFO_FAILED", "Unable to fetch Google account profile", status_code=401)
    return dict(resp.json())


async def refresh_google_access_token(
    *,
    refresh_token: str,
    client_id: str,
    client_secret: str,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
    if resp.status_code != 200:
        raise AppError(
            "GOOGLE_TOKEN_REFRESH_FAILED",
            "Your Google authorization expired or was revoked. Please sign in with Google again.",
            status_code=401,
        )
    return dict(resp.json())


async def provision_or_login_google_user(
    db: MongoDatabase,
    workspace_id: uuid.UUID,
    *,
    google_sub: str,
    email: str,
    name: str,
) -> tuple[User, Workspace, Organization, str]:
    normalized_email = email.strip().lower()
    ws = await find_one(db, Workspace, {"id": workspace_id})
    if ws is None:
        raise AppError("WORKSPACE_NOT_FOUND", "Workspace not found", status_code=404)
    org = await find_one(db, Organization, {"id": ws.organization_id})
    if org is None:
        raise AppError("ORGANIZATION_NOT_FOUND", "Organization not found", status_code=404)

    ext_sub = f"google:{google_sub}"
    user = await find_one(db, User, {"$or": [{"email": normalized_email}, {"external_sub": ext_sub}]})
    if user is None:
        user = User(
            external_sub=ext_sub,
            email=normalized_email,
            name=name.strip() or normalized_email.split("@")[0],
            department="Engineering",
            mfa_enabled=True,
            is_active=True,
            last_login_at=datetime.now(UTC),
        )
        await insert_doc(db, user)
    else:
        if not user.is_active:
            raise AppError("USER_INACTIVE", "User account is disabled", status_code=403)
        user.last_login_at = datetime.now(UTC)
        if name.strip() and not user.name:
            user.name = name.strip()
        await save_doc(db, user)

    membership = await find_one(db, Membership, {"user_id": user.id, "workspace_id": ws.id})
    if membership is None:
        dev_role = await find_one(db, Role, {"name": "developer"})
        if dev_role is None:
            raise AppError("ROLE_NOT_FOUND", "Default developer role is not configured", status_code=500)
        membership = Membership(
            user_id=user.id,
            organization_id=org.id,
            workspace_id=ws.id,
            role_id=dev_role.id,
            status="active",
        )
        await insert_doc(db, membership)
        role_name = dev_role.name
    else:
        role = await find_one(db, Role, {"id": membership.role_id})
        role_name = role.name if role is not None else "developer"

    return user, ws, org, role_name


async def upsert_user_google_connection(
    db: MongoDatabase,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    google_sub: str,
    email: str,
    token_response: dict[str, Any],
    settings: Settings | None = None,
) -> UserOAuthConnection:
    cfg = settings or get_settings()
    existing = await find_one(
        db,
        UserOAuthConnection,
        {"workspace_id": workspace_id, "user_id": user_id, "provider": "google"},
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

    if existing is None:
        conn = UserOAuthConnection(
            workspace_id=workspace_id,
            user_id=user_id,
            provider="google",
            provider_sub=google_sub,
            provider_email=email.strip().lower(),
            granted_scopes=scopes,
            encrypted_tokens=encrypted,
            status="connected",
        )
        await insert_doc(db, conn)
        return conn

    existing.provider_sub = google_sub
    existing.provider_email = email.strip().lower()
    existing.granted_scopes = scopes
    existing.encrypted_tokens = encrypted
    existing.status = "connected"
    await save_doc(db, existing)
    return existing


def clear_user_google_credential_cache(workspace_id: uuid.UUID, user_id: uuid.UUID, settings: Settings | None = None) -> None:
    cache_file = _oauth_cache_root(settings) / str(workspace_id) / "users" / str(user_id) / "credentials.json"
    if cache_file.exists():
        cache_file.unlink()


async def disconnect_user_google(
    db: MongoDatabase,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    settings: Settings | None = None,
) -> None:
    await delete_many_docs(
        db,
        UserOAuthConnection,
        {"workspace_id": workspace_id, "user_id": user_id, "provider": "google"},
    )
    clear_user_google_credential_cache(workspace_id, user_id, settings)


async def resolve_google_user_stdio_env(
    db: MongoDatabase,
    server: McpServer,
    user_id: uuid.UUID | None,
    *,
    require_user_auth: bool = True,
    settings: Settings | None = None,
) -> dict[str, str]:
    """Return isolated `GMAIL_OAUTH_PATH` + `GMAIL_CREDENTIALS_PATH` for the calling user (never host defaults)."""
    cfg = settings or get_settings()
    ws_dir = _oauth_cache_root(cfg) / str(server.workspace_id)
    oauth_cfg = await get_or_bootstrap_google_client(db, server.workspace_id, cfg)
    if oauth_cfg is None:
        raise AppError(
            "GOOGLE_OAUTH_NOT_CONFIGURED",
            "Administrator has not configured Google OAuth credentials for this workspace yet.",
            status_code=412,
        )

    client_secret = decrypt_secret(oauth_cfg.encrypted_client_secret, cfg)
    oauth_json_path = _write_private_json(
        ws_dir / "gcp-oauth.keys.json",
        {
            "web": {
                "client_id": oauth_cfg.client_id,
                "project_id": oauth_cfg.project_id or "mcp-nexus",
                "auth_uri": GOOGLE_AUTH_ENDPOINT,
                "token_uri": GOOGLE_TOKEN_ENDPOINT,
                "client_secret": client_secret,
                "redirect_uris": [oauth_cfg.redirect_uri],
            }
        },
    )

    if user_id is None:
        if require_user_auth:
            raise AppError(
                "GOOGLE_ACCOUNT_NOT_CONNECTED",
                "User authentication with Google is required before running this server's tools.",
                status_code=403,
            )
        # System discovery/health probe: intentionally point to a non-existent path so host ~/.gmail-mcp/credentials.json is never used
        return {
            "GMAIL_OAUTH_PATH": oauth_json_path,
            "GMAIL_CREDENTIALS_PATH": str(ws_dir / "_no_user_credentials.json"),
        }

    conn = await find_one(
        db,
        UserOAuthConnection,
        {"workspace_id": server.workspace_id, "user_id": user_id, "provider": "google", "status": "connected"},
    )
    if conn is None:
        raise AppError(
            "GOOGLE_ACCOUNT_NOT_CONNECTED",
            f"Your personal Google account is not connected for '{server.name}'. Sign in with Google to authorize your own account.",
            status_code=403,
        )

    required_scopes = get_server_required_scopes(server)
    granted_set = set(conn.granted_scopes or [])
    missing_scopes = [s for s in required_scopes if s not in granted_set]
    if missing_scopes:
        raise AppError(
            "GOOGLE_SCOPE_MISSING",
            f"Your Google connection is missing required permissions for '{server.name}'. Re-connect with Google and select {server.name}.",
            status_code=403,
        )

    tokens = json.loads(decrypt_secret(conn.encrypted_tokens, cfg))
    now_ms = int(time.time() * 1000)
    expiry_ms = int(tokens.get("expiry_date") or 0)
    if tokens.get("refresh_token") and expiry_ms <= now_ms + 120_000:
        refreshed = await refresh_google_access_token(
            refresh_token=str(tokens["refresh_token"]),
            client_id=oauth_cfg.client_id,
            client_secret=client_secret,
        )
        tokens["access_token"] = str(refreshed.get("access_token") or tokens.get("access_token") or "")
        tokens["expiry_date"] = int((time.time() + int(refreshed.get("expires_in", 3600))) * 1000)
        if refreshed.get("scope"):
            tokens["scope"] = str(refreshed["scope"])
            conn.granted_scopes = [s for s in tokens["scope"].split() if s]
        conn.encrypted_tokens = encrypt_secret(json.dumps(tokens), cfg)
        await save_doc(db, conn)

    user_creds_path = _write_private_json(
        ws_dir / "users" / str(user_id) / "credentials.json",
        tokens,
    )
    return {
        "GMAIL_OAUTH_PATH": oauth_json_path,
        "GMAIL_CREDENTIALS_PATH": user_creds_path,
    }


def mask_google_client_config(cfg_doc: GoogleOAuthClientConfig | None, fallback_redirect: str) -> dict[str, Any]:
    if cfg_doc is None:
        return {
            "configured": False,
            "clientId": "",
            "clientSecretPreview": "",
            "projectId": "",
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
        "projectId": cfg_doc.project_id,
        "redirectUri": cfg_doc.redirect_uri,
    }
