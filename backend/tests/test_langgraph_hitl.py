import uuid

import httpx
import pytest

from app.core.config import get_settings
from app.db.base import find_many, find_one
from app.db.session import MongoDatabase
from app.models.orchestration import AgentCheckpoint, AgentRun, ModelProviderConfig
from app.rag.store import pinecone_store
from tests.conftest import get_auth_headers


@pytest.fixture(autouse=True)
def _phase4_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINECONE_IN_MEMORY", "true")
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()


async def test_cross_server_langgraph_task_execution(client: httpx.AsyncClient, db_session: MongoDatabase) -> None:
    headers = await get_auth_headers(client, "developer")
    resp = await client.post(
        "/assistant/message",
        json={
            "prompt": "Investigate revenue drop across postgres SQL tables and observability error logs",
            "mode": "read_only_auto",
            "selectedServerIds": [],
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    conv = resp.json()
    assert len(conv["messages"]) >= 2
    assistant_msg = conv["messages"][-1]
    assert assistant_msg["role"] == "assistant"
    stage_names = [s["stage"] for s in assistant_msg["stages"]]
    assert "Planning" in stage_names
    assert "Discovery" in stage_names
    assert "Validation" in stage_names
    assert "Evaluation" in stage_names
    assert len(assistant_msg["executionResults"]) >= 1

    runs_resp = await client.get("/assistant/runs", headers=headers)
    assert runs_resp.status_code == 200
    assert len(runs_resp.json()) >= 1

    ckpts = await find_many(db_session, AgentCheckpoint)
    assert len(ckpts) >= 4


async def test_langgraph_hitl_approval_suspend_and_resume(client: httpx.AsyncClient, db_session: MongoDatabase) -> None:
    dev_headers = await get_auth_headers(client, "developer")
    admin_headers = await get_auth_headers(client, "administrator")

    resp = await client.post(
        "/assistant/message",
        json={
            "prompt": "Write patch file inside operational directory",
            "mode": "supervised_write",
            "selectedServerIds": [],
        },
        headers=dev_headers,
    )
    assert resp.status_code == 200, resp.text
    conv = resp.json()
    assistant_msg = conv["messages"][-1]
    approval_id = assistant_msg.get("pendingApprovalId")
    assert approval_id is not None

    run_before = await find_one(db_session, AgentRun, {"id": uuid.UUID(assistant_msg["agentRunId"])})
    assert run_before is not None
    assert run_before.status == "awaiting_approval"

    approve_resp = await client.post(
        f"/approvals/{approval_id}/approve",
        json={"reason": "Approved patch operation"},
        headers=admin_headers,
    )
    assert approve_resp.status_code == 200, approve_resp.text
    assert approve_resp.json()["status"] == "approved"

    run_after = await find_one(db_session, AgentRun, {"id": run_before.id})
    assert run_after is not None
    assert run_after.status == "completed"
    assert run_after.pending_approval_id is None


async def test_model_provider_secret_encrypted_and_not_leaked(client: httpx.AsyncClient, db_session: MongoDatabase) -> None:
    headers = await get_auth_headers(client, "administrator")
    secret_key = "sk-super-secret-openai-test-value-9911"
    resp = await client.post(
        "/settings/model-providers",
        json={
            "name": "Enterprise OpenAI",
            "providerType": "openai_compatible",
            "baseUrl": "https://api.openai.com/v1",
            "defaultModel": "gpt-4o-mini",
            "apiKey": secret_key,
            "isDefault": True,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["hasApiKey"] is True
    assert secret_key not in str(data)

    settings_resp = await client.get("/settings", headers=headers)
    assert settings_resp.status_code == 200
    assert secret_key not in settings_resp.text

    stored = await find_one(db_session, ModelProviderConfig, {"name": "Enterprise OpenAI"})
    assert stored is not None
    assert stored.encrypted_api_key is not None
    assert stored.encrypted_api_key != secret_key

    del_resp = await client.delete(f"/settings/model-providers/{data['id']}", headers=headers)
    assert del_resp.status_code == 200
