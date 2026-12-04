import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from app.core.exceptions import AppError
from app.db.base import find_one
from app.db.session import get_database
from app.mcp.client_manager import mcp_client_manager
from app.models.mcp import McpServer
from tests.conftest import get_auth_headers

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.mark.asyncio
async def test_atlassian_jira_per_user_oauth_and_discovery(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_headers = await get_auth_headers(client, "administrator")
    dev_headers = await get_auth_headers(client, "developer")

    # Developer cannot modify workspace Atlassian OAuth app
    forbidden_res = await client.put(
        "/auth/atlassian/admin-config",
        headers=dev_headers,
        json={"clientId": "bad", "clientSecret": "bad"},
    )
    assert forbidden_res.status_code == 403

    # Admin configures Atlassian OAuth app
    cfg_res = await client.put(
        "/auth/atlassian/admin-config",
        headers=admin_headers,
        json={
            "clientId": "F6QfhHJA4uBkRdW6Ya94sJ0xqVln9Yvj",
            "clientSecret": "atlassian-test-secret",
            "redirectUri": "http://localhost:5173/auth/atlassian/callback",
        },
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["configured"] is True

    # Admin registers Jira Cloud MCP server & runs live STDIO capability sync
    jira_scopes = ["read:jira-work", "write:jira-work", "read:jira-user", "offline_access"]
    srv_res = await client.post(
        "/servers",
        headers=admin_headers,
        json={
            "name": "Jira Cloud",
            "namespace": "jira-test",
            "description": "Per-user Atlassian Jira Cloud MCP server",
            "transport": "stdio",
            "protocolVersion": "2025-11-25",
            "ownerTeam": "Engineering",
            "tags": ["atlassian", "jira"],
            "stdioConfig": {
                "command": sys.executable,
                "args": ["-m", "mcp_servers.jira_server"],
                "envRefs": {"PYTHONPATH": str(BACKEND_DIR)},
                "cwd": str(BACKEND_DIR),
            },
            "authConfig": {
                "mode": "per_user_oauth",
                "provider": "atlassian",
                "scopes": jira_scopes,
            },
        },
    )
    assert srv_res.status_code == 201, srv_res.text
    server_id = srv_res.json()["id"]

    sync_res = await client.post(f"/servers/{server_id}/sync", headers=admin_headers)
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["syncedTools"] == 6

    # Mock Atlassian OAuth exchange + accessible resources + /myself
    async def fake_exchange(*, code: str, **_: Any) -> dict[str, Any]:
        return {
            "access_token": f"token-for-{code}",
            "refresh_token": f"refresh-for-{code}",
            "expires_in": 3600,
            "token_type": "Bearer",
            "scope": " ".join(jira_scopes),
        }

    async def fake_resources(access_token: str) -> list[dict[str, Any]]:
        cloud = "cloud-dev" if "dev" in access_token else "cloud-admin"
        return [{"id": cloud, "url": f"https://{cloud}.atlassian.net", "name": f"Site {cloud}"}]

    async def fake_myself(access_token: str, cloud_id: str) -> dict[str, Any]:
        return {
            "accountId": f"acc-{cloud_id}",
            "emailAddress": f"{cloud_id}@company.com",
            "displayName": f"User {cloud_id}",
        }

    monkeypatch.setattr("app.api.v1.auth.exchange_atlassian_code", fake_exchange)
    monkeypatch.setattr("app.api.v1.auth.fetch_atlassian_accessible_resources", fake_resources)
    monkeypatch.setattr("app.api.v1.auth.fetch_jira_myself", fake_myself)

    # Developer authorizes Jira in 1 click
    start_res = await client.post(
        "/auth/atlassian/start",
        headers=dev_headers,
        json={"serverIds": [server_id]},
    )
    assert start_res.status_code == 200
    state_val = unquote(start_res.json()["authUrl"].split("state=")[1].split("&")[0])
    cb_res = await client.post(
        "/auth/atlassian/callback",
        headers=dev_headers,
        json={"code": "dev-code", "state": state_val},
    )
    assert cb_res.status_code == 200, cb_res.text
    assert cb_res.json()["siteUrl"] == "https://cloud-dev.atlassian.net"
    assert server_id in cb_res.json()["connectedServerIds"]

    # Developer resolves to Developer's own Jira token; Admin (not connected) is rejected cleanly
    db = get_database()
    srv_doc = await find_one(db, McpServer, {"id": uuid.UUID(server_id)})
    assert srv_doc is not None

    dev_env, _ = await mcp_client_manager.resolve_server_credentials(
        db,
        srv_doc,
        user_id=uuid.UUID("30000000-0000-4000-8000-000000000002"),
        require_user_auth=True,
    )
    assert dev_env["ATLASSIAN_ACCESS_TOKEN"] == "token-for-dev-code"
    assert dev_env["ATLASSIAN_CLOUD_ID"] == "cloud-dev"

    with pytest.raises(AppError) as exc_info:
        await mcp_client_manager.resolve_server_credentials(
            db,
            srv_doc,
            user_id=uuid.UUID("30000000-0000-4000-8000-000000000001"),
            require_user_auth=True,
        )
    assert exc_info.value.code == "ATLASSIAN_ACCOUNT_NOT_CONNECTED"
