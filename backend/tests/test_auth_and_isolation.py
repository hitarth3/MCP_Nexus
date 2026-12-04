import httpx
import pytest

from app.core.config import Settings
from tests.conftest import get_auth_headers


async def test_health_and_readiness(client: httpx.AsyncClient) -> None:
    h = await client.get("/health")
    assert h.status_code == 200
    assert h.json()["mcpMode"] == "live_mcp"

    r = await client.get("/ready")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"


async def test_unauthenticated_requests_rejected(client: httpx.AsyncClient) -> None:
    resp = await client.get("/servers")
    assert resp.status_code == 401


async def test_viewer_cannot_register_or_delete_servers(client: httpx.AsyncClient) -> None:
    headers = await get_auth_headers(client, "viewer")
    resp = await client.post(
        "/servers",
        headers=headers,
        json={
            "name": "Unauthorized Server",
            "namespace": "unauth-srv",
            "description": "Should fail RBAC",
            "transport": "stdio",
            "stdioConfig": {"command": "echo", "args": [], "envRefs": {}},
        },
    )
    assert resp.status_code == 403


async def test_workspace_isolation_blocks_foreign_workspace(client: httpx.AsyncClient) -> None:
    headers = await get_auth_headers(client, "administrator")
    headers["X-Workspace-ID"] = "20000000-0000-4000-8000-000000000002"
    resp = await client.get("/servers", headers=headers)
    assert resp.status_code == 403


async def test_service_api_client_authentication(client: httpx.AsyncClient) -> None:
    # Registered viewer API client
    resp = await client.get(
        "/servers",
        headers={"X-Client-ID": "nx_cli_test_runner", "X-Client-Secret": "nx_sec_test_runner"},
    )
    assert resp.status_code == 200
    assert resp.json()["total"] >= 4

    bad_resp = await client.get(
        "/servers",
        headers={"X-Client-ID": "nx_cli_test_runner", "X-Client-Secret": "wrong-secret"},
    )
    assert bad_resp.status_code == 401


def test_production_config_rejects_dev_auth_and_default_secrets() -> None:
    with pytest.raises(ValueError):
        Settings(app_env="production", enable_dev_auth=True)
