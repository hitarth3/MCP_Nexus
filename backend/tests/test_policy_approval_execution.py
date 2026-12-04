import httpx

from app.db.base import find_one, save_doc
from app.db.session import MongoDatabase
from app.models.governance import Approval
from app.security.approval_service import verify_approval_for_execution
from tests.conftest import get_auth_headers


async def test_policy_simulation_and_execution_idempotency(client: httpx.AsyncClient) -> None:
    headers = await get_auth_headers(client, "developer")

    sim_deny = await client.post(
        "/security/simulate",
        headers=headers,
        json={"role": "viewer", "operationType": "write", "riskLevel": "medium"},
    )
    assert sim_deny.status_code == 200
    assert sim_deny.json()["decision"] == "deny"

    tools = (await client.get("/tools", headers=headers)).json()
    pg_read = next(t for t in tools if t["namespace"] == "pg-live" and t["name"] == "query_readonly")

    sim_allow = await client.post(
        "/security/simulate",
        headers=headers,
        json={"role": "developer", "operationType": "read", "riskLevel": "low", "serverNamespace": "pg-live", "toolName": "query_readonly"},
    )
    assert sim_allow.status_code == 200
    assert sim_allow.json()["decision"] == "allow"

    # Submit idempotent read execution twice -> returns same execution ID
    payload = {
        "serverId": pg_read["serverId"],
        "toolId": pg_read["id"],
        "arguments": {"sql": "SELECT 1;"},
        "idempotencyKey": "idem-read-test-001",
    }
    r1 = await client.post("/executions", headers=headers, json=payload)
    r2 = await client.post("/executions", headers=headers, json=payload)
    assert r1.status_code == 202
    assert r2.status_code == 202
    assert r1.json()["execution"]["id"] == r2.json()["execution"]["id"]
    assert r1.json()["execution"]["lifecycleStatus"] == "succeeded"


async def test_approval_lifecycle_and_modified_argument_rejection(
    client: httpx.AsyncClient, db_session: MongoDatabase
) -> None:
    dev_headers = await get_auth_headers(client, "developer")
    op_headers = await get_auth_headers(client, "operator")

    tools = (await client.get("/tools", headers=dev_headers)).json()
    fs_write = next(t for t in tools if t["namespace"] == "fs-live" and t["name"] == "write_file")

    # Developer submits write tool -> enters awaiting_approval
    resp = await client.post(
        "/tools/execute",
        headers=dev_headers,
        json={
            "serverId": fs_write["serverId"],
            "toolId": fs_write["id"],
            "arguments": {"relative_path": "approval-test.txt", "content": "approved payload"},
            "source": "playground",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["execution"]["lifecycleStatus"] == "awaiting_approval"
    approval_id = body["approvalCreated"]["id"]
    exec_id = body["execution"]["id"]

    # Developer lacks approvals:decide permission
    dev_approve = await client.post(f"/approvals/{approval_id}/approve", headers=dev_headers, json={"reason": "self"})
    assert dev_approve.status_code == 403

    # Verify modified arguments are rejected before approval is consumed
    import uuid

    apr_row = await find_one(db_session, Approval, {"id": uuid.UUID(approval_id)})
    assert apr_row is not None
    apr_row.status = "approved"
    ok_modified, msg_modified = verify_approval_for_execution(
        apr_row,
        server_id=fs_write["serverId"],
        tool_id=fs_write["id"],
        arguments={"relative_path": "approval-test.txt", "content": "TAMPERED"},
    )
    assert ok_modified is False
    assert "mismatch" in msg_modified.lower()

    # Reset back to pending for full API operator approval flow
    apr_row.status = "pending"
    await save_doc(db_session, apr_row)

    approved = await client.post(
        f"/approvals/{approval_id}/approve",
        headers=op_headers,
        json={"reason": "Approved staging restart"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    # Execution transitioned to succeeded and events recorded
    exec_check = await client.get(f"/executions/{exec_id}", headers=op_headers)
    assert exec_check.status_code == 200
    assert exec_check.json()["lifecycleStatus"] == "succeeded"

    events = await client.get(f"/executions/{exec_id}/events", headers=op_headers)
    assert events.status_code == 200
    statuses = [e["toStatus"] for e in events.json()]
    assert statuses == ["queued", "validating", "awaiting_approval", "running", "succeeded"]
