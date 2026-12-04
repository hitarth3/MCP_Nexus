import sys
from pathlib import Path

import httpx

from app.core.security import decrypt_secret
from app.db.base import find_one
from app.db.session import MongoDatabase
from app.models.mcp import ServerCredential
from tests.conftest import get_auth_headers

BACKEND_DIR = Path(__file__).resolve().parents[1]


async def test_server_registration_validation_and_mock_flag(client: httpx.AsyncClient) -> None:
    headers = await get_auth_headers(client, "administrator")

    # Validation error for missing httpConfig on streamable_http
    bad = await client.post(
        "/servers",
        headers=headers,
        json={
            "name": "Bad HTTP",
            "namespace": "bad-http",
            "description": "Missing httpConfig",
            "transport": "streamable_http",
        },
    )
    assert bad.status_code == 422
    assert bad.json()["code"] == "VALIDATION_ERROR"

    # Valid registration
    created = await client.post(
        "/servers",
        headers=headers,
        json={
            "name": "Analytics Warehouse",
            "namespace": "wh-analytics",
            "description": "Warehouse MCP server",
            "transport": "streamable_http",
            "protocolVersion": "2025-06-18",
            "ownerTeam": "BI",
            "tags": ["analytics"],
            "httpConfig": {
                "endpointUrl": "https://wh.internal/mcp",
                "authType": "bearer",
                "credentialRef": "vault://bi/wh/token",
                "timeoutMs": 12000,
            },
        },
    )
    assert created.status_code == 201
    srv = created.json()
    assert srv["namespace"] == "wh-analytics"
    assert "isMockAdapter" not in srv

    # Probing an unreachable remote HTTP endpoint returns graceful reachability failure
    probe = await client.post(f"/servers/{srv['id']}/test", headers=headers)
    assert probe.status_code == 200
    assert probe.json()["reachable"] is False

    # Duplicate namespace rejected
    dup = await client.post(
        "/servers",
        headers=headers,
        json={
            "name": "Dup",
            "namespace": "wh-analytics",
            "description": "Dup",
            "transport": "stdio",
            "stdioConfig": {"command": "uvx", "args": [], "envRefs": {}},
        },
    )
    assert dup.status_code == 422
    assert dup.json()["code"] == "DUPLICATE_NAMESPACE"


async def test_credential_encryption_and_redaction(client: httpx.AsyncClient, db_session: MongoDatabase) -> None:
    headers = await get_auth_headers(client, "administrator")
    raw_secret = "super-secret-api-token-987654"
    resp = await client.post(
        "/credentials",
        headers=headers,
        json={
            "referenceUri": "vault://test/api/secret",
            "label": "Test Secret",
            "credentialType": "bearer",
            "secretValue": raw_secret,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert raw_secret not in str(body)
    assert "••••" in body["maskedPreview"]

    row = await find_one(db_session, ServerCredential, {"reference_uri": "vault://test/api/secret"})
    assert row is not None
    assert row.encrypted_secret != raw_secret
    assert decrypt_secret(row.encrypted_secret) == raw_secret


async def test_execution_history_survives_server_deletion(client: httpx.AsyncClient) -> None:
    headers = await get_auth_headers(client, "administrator")
    created = await client.post(
        "/servers",
        headers=headers,
        json={
            "name": "Ephemeral Server",
            "namespace": "ephemeral-srv",
            "description": "Will be deleted",
            "transport": "stdio",
            "stdioConfig": {
                "command": sys.executable,
                "args": ["-m", "mcp_servers.analytics_server"],
                "envRefs": {"PYTHONPATH": str(BACKEND_DIR)},
                "cwd": str(BACKEND_DIR),
            },
        },
    )
    srv = created.json()
    await client.post(f"/servers/{srv['id']}/connect", headers=headers)

    details = await client.get(f"/servers/{srv['id']}", headers=headers)
    tools = {t["name"]: t["id"] for t in details.json()["tools"]}
    tool_id = tools["profile_csv"]

    exec_resp = await client.post(
        "/executions",
        headers=headers,
        json={"serverId": srv["id"], "toolId": tool_id, "arguments": {"csv_text": "a,b\n1,2\n"}},
    )
    assert exec_resp.status_code == 202
    exec_id = exec_resp.json()["execution"]["id"]

    # Delete server
    del_resp = await client.delete(f"/servers/{srv['id']}", headers=headers)
    assert del_resp.status_code == 200

    # Execution snapshot remains intact
    hist = await client.get(f"/executions/{exec_id}", headers=headers)
    assert hist.status_code == 200
    assert hist.json()["serverName"] == "Ephemeral Server"
    assert hist.json()["lifecycleStatus"] == "succeeded"
