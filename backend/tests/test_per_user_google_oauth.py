import json
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.db.base import find_one
from app.db.session import get_database
from app.mcp.client_manager import mcp_client_manager
from app.models.mcp import McpServer
from tests.conftest import get_auth_headers


@pytest.mark.asyncio
async def test_developer_cannot_register_edit_or_toggle_servers(client: httpx.AsyncClient) -> None:
    admin_headers = await get_auth_headers(client, "administrator")
    dev_headers = await get_auth_headers(client, "developer")

    # Developer can read the listed servers
    list_res = await client.get("/servers", headers=dev_headers)
    assert list_res.status_code == 200
    items = list_res.json()["items"]
    assert len(items) > 0
    first_id = items[0]["id"]

    # Developer cannot create, edit, or toggle servers
    create_res = await client.post(
        "/servers",
        headers=dev_headers,
        json={
            "name": "Unauthorized Dev Server",
            "namespace": "unauth-dev-srv",
            "description": "Should be blocked",
            "transport": "stdio",
            "protocolVersion": "2025-11-25",
            "ownerTeam": "Engineering",
            "tags": [],
            "stdioConfig": {"command": sys.executable, "args": ["-c", "print(1)"], "envRefs": {}},
        },
    )
    assert create_res.status_code == 403

    toggle_res = await client.post(f"/servers/{first_id}/toggle-disable", headers=dev_headers)
    assert toggle_res.status_code == 403

    patch_res = await client.patch(
        f"/servers/{first_id}",
        headers=dev_headers,
        json={"description": "Tampered"},
    )
    assert patch_res.status_code == 403

    # Admin still retains full server config access
    admin_cfg_res = await client.get("/auth/google/admin-config", headers=admin_headers)
    assert admin_cfg_res.status_code == 200


@pytest.mark.asyncio
async def test_google_oauth_one_click_login_and_per_user_isolation(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("OAUTH_CACHE_DIR", str(tmp_path / "oauth_cache"))
    from app.core.config import get_settings

    get_settings.cache_clear()

    admin_headers = await get_auth_headers(client, "administrator")
    dev_headers = await get_auth_headers(client, "developer")

    # Developer cannot modify workspace Google OAuth config
    forbidden_cfg = await client.put(
        "/auth/google/admin-config",
        headers=dev_headers,
        json={"clientId": "bad", "clientSecret": "bad"},
    )
    assert forbidden_cfg.status_code == 403

    # Admin configures Google OAuth client & registers a per-user Google OAuth MCP server
    cfg_res = await client.put(
        "/auth/google/admin-config",
        headers=admin_headers,
        json={
            "clientId": "test-google-client-id.apps.googleusercontent.com",
            "clientSecret": "test-google-client-secret",
            "projectId": "test-project",
            "redirectUri": "http://localhost:5173/auth/google/callback",
        },
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["configured"] is True

    gmail_scopes = [
        "https://www.googleapis.com/auth/gmail.modify",
        "https://www.googleapis.com/auth/gmail.settings.basic",
    ]
    srv_res = await client.post(
        "/servers",
        headers=admin_headers,
        json={
            "name": "Gmail OAuth Test",
            "namespace": "gmail-oauth-test",
            "description": "Per-user Google OAuth Gmail server",
            "transport": "stdio",
            "protocolVersion": "2025-11-25",
            "ownerTeam": "Platform",
            "tags": ["google", "gmail"],
            "stdioConfig": {"command": sys.executable, "args": ["-c", "print(1)"], "envRefs": {}},
            "authConfig": {
                "mode": "per_user_oauth",
                "provider": "google",
                "scopes": gmail_scopes,
            },
        },
    )
    assert srv_res.status_code == 201, srv_res.text
    server_id = srv_res.json()["id"]

    # Public login page discovers admin-listed Google OAuth services
    avail_res = await client.get("/auth/google/available-services")
    assert avail_res.status_code == 200
    avail_data = avail_res.json()
    assert avail_data["configured"] is True
    assert any(s["namespace"] == "gmail-oauth-test" for s in avail_data["services"])

    # Mock Google code exchange & userinfo for two distinct developers: Alice and Bob
    fake_identities: dict[str, dict[str, Any]] = {
        "code-alice": {
            "sub": "google-sub-alice",
            "email": "alice.dev@company.com",
            "name": "Alice Developer",
            "token": "alice-access-token",
            "refresh": "alice-refresh-token",
        },
        "code-bob": {
            "sub": "google-sub-bob",
            "email": "bob.dev@company.com",
            "name": "Bob Developer",
            "token": "bob-access-token",
            "refresh": "bob-refresh-token",
        },
    }

    async def fake_exchange_code(*, code: str, **_: Any) -> dict[str, Any]:
        ident = fake_identities[code]
        return {
            "access_token": ident["token"],
            "refresh_token": ident["refresh"],
            "expires_in": 3600,
            "token_type": "Bearer",
            "scope": f"openid email profile {' '.join(gmail_scopes)}",
        }

    async def fake_userinfo(access_token: str) -> dict[str, Any]:
        for ident in fake_identities.values():
            if ident["token"] == access_token:
                return {"sub": ident["sub"], "email": ident["email"], "name": ident["name"]}
        raise AssertionError(f"Unexpected token {access_token}")

    monkeypatch.setattr("app.api.v1.auth.exchange_google_code", fake_exchange_code)
    monkeypatch.setattr("app.api.v1.auth.fetch_google_userinfo", fake_userinfo)

    # Alice signs in with 1 click -> gets developer session + isolated Gmail credential
    start_alice = await client.post("/auth/google/start", json={"serverIds": [server_id]})
    assert start_alice.status_code == 200
    state_alice = start_alice.json()["authUrl"].split("state=")[1].split("&")[0]
    from urllib.parse import unquote

    cb_alice = await client.post(
        "/auth/google/callback",
        json={"code": "code-alice", "state": unquote(state_alice)},
    )
    assert cb_alice.status_code == 200, cb_alice.text
    alice_payload = cb_alice.json()
    alice_jwt = alice_payload["session"]["accessToken"]
    alice_id = uuid.UUID(alice_payload["session"]["user"]["id"])
    assert alice_payload["session"]["user"]["role"] == "developer"
    assert alice_payload["connectedEmail"] == "alice.dev@company.com"
    assert server_id in alice_payload["connectedServerIds"]

    # Bob signs in separately -> gets Bob's own developer session + isolated credential
    start_bob = await client.post("/auth/google/start", json={"serverIds": [server_id]})
    state_bob = unquote(start_bob.json()["authUrl"].split("state=")[1].split("&")[0])
    cb_bob = await client.post(
        "/auth/google/callback",
        json={"code": "code-bob", "state": state_bob},
    )
    assert cb_bob.status_code == 200, cb_bob.text
    bob_id = uuid.UUID(cb_bob.json()["session"]["user"]["id"])
    assert bob_id != alice_id

    # Verify status endpoint shows Alice's own email under Alice's JWT
    alice_status = await client.get(
        "/auth/google/status",
        headers={"Authorization": f"Bearer {alice_jwt}"},
    )
    assert alice_status.status_code == 200
    assert alice_status.json()["email"] == "alice.dev@company.com"

    # Verify unconnected developer@mcpnexus.dev is BLOCKED from reusing Alice's or host credentials
    db = get_database()
    srv_doc = await find_one(db, McpServer, {"id": uuid.UUID(server_id)})
    assert srv_doc is not None

    from app.core.exceptions import AppError

    with pytest.raises(AppError) as exc_info:
        await mcp_client_manager.resolve_server_credentials(
            db,
            srv_doc,
            user_id=uuid.UUID("30000000-0000-4000-8000-000000000002"),
            require_user_auth=True,
        )
    assert exc_info.value.code == "GOOGLE_ACCOUNT_NOT_CONNECTED"

    # Verify Alice and Bob resolve strictly to their own isolated credential files
    alice_env, _ = await mcp_client_manager.resolve_server_credentials(db, srv_doc, user_id=alice_id)
    bob_env, _ = await mcp_client_manager.resolve_server_credentials(db, srv_doc, user_id=bob_id)
    assert alice_env["GMAIL_CREDENTIALS_PATH"] != bob_env["GMAIL_CREDENTIALS_PATH"]

    alice_creds = json.loads(Path(alice_env["GMAIL_CREDENTIALS_PATH"]).read_text(encoding="utf-8"))
    bob_creds = json.loads(Path(bob_env["GMAIL_CREDENTIALS_PATH"]).read_text(encoding="utf-8"))
    assert alice_creds["access_token"] == "alice-access-token"
    assert bob_creds["access_token"] == "bob-access-token"

    # System probe without user_id never loads host ~/.gmail-mcp/credentials.json
    probe_env, _ = await mcp_client_manager.resolve_server_credentials(
        db, srv_doc, user_id=None, require_user_auth=False
    )
    assert probe_env["GMAIL_CREDENTIALS_PATH"].endswith("_no_user_credentials.json")

    get_settings.cache_clear()
