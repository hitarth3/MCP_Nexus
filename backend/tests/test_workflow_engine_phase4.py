import httpx
import pytest

from app.core.config import get_settings
from app.rag.store import pinecone_store
from app.workflows.expressions import evaluate_condition
from app.workflows.validator import validate_workflow_graph
from tests.conftest import get_auth_headers


@pytest.fixture(autouse=True)
def _phase4_wf_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINECONE_IN_MEMORY", "true")
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()


def test_workflow_validator_detects_cycles_bad_refs_and_unsafe_ast() -> None:
    cyclic = validate_workflow_graph(
        nodes=[
            {"id": "a", "data": {"kind": "trigger", "label": "Start"}},
            {"id": "b", "data": {"kind": "transform", "label": "Step B"}},
        ],
        edges=[
            {"id": "e1", "source": "a", "target": "b"},
            {"id": "e2", "source": "b", "target": "a"},
        ],
    )
    assert not cyclic.valid
    assert any("cycle" in err.lower() for err in cyclic.errors)

    bad_ref = validate_workflow_graph(
        nodes=[
            {"id": "a", "data": {"kind": "trigger", "label": "Start"}},
            {"id": "b", "data": {"kind": "transform", "label": "T", "transformScript": "{\"v\": \"{{steps.missing.x}}\"}"}},
        ],
        edges=[{"id": "e1", "source": "a", "target": "b"}],
    )
    assert not bad_ref.valid
    assert any("unknown step" in err.lower() for err in bad_ref.errors)

    with pytest.raises(ValueError):
        evaluate_condition("__import__('os').system('echo pwn')", {"steps": {}, "trigger": {}})


async def test_example_workflows_validate_and_execute_cross_server(client: httpx.AsyncClient) -> None:
    admin_headers = await get_auth_headers(client, "administrator")
    ex_resp = await client.get("/workflows/examples", headers=admin_headers)
    assert ex_resp.status_code == 200
    examples = ex_resp.json()
    assert len(examples) == 3

    # Save & execute Data Quality Investigation (no approval gate -> completes with cross-server steps)
    dq = examples[0]
    save_resp = await client.post("/workflows", json=dq, headers=admin_headers)
    assert save_resp.status_code == 200, save_resp.text
    wf_id = save_resp.json()["id"]

    run_resp = await client.post(f"/workflows/{wf_id}/run", json={"triggerInput": {"window": "24h"}}, headers=admin_headers)
    assert run_resp.status_code == 200, run_resp.text
    run_data = run_resp.json()
    assert run_data["status"] == "completed"
    assert len(run_data["steps"]) == len(dq["nodes"])
    assert any(s["kind"] == "mcp_tool" and s["status"] == "completed" for s in run_data["steps"])

    # Save & execute GitHub Issue Investigation -> pauses cleanly at approval gate, then resumes on approve
    gh = examples[1]
    save_gh = await client.post("/workflows", json=gh, headers=admin_headers)
    assert save_gh.status_code == 200
    gh_id = save_gh.json()["id"]

    gh_run_resp = await client.post(f"/workflows/{gh_id}/run", json={}, headers=admin_headers)
    assert gh_run_resp.status_code == 200, gh_run_resp.text
    gh_run = gh_run_resp.json()
    assert gh_run["status"] == "awaiting_approval"
    approval_id = gh_run["pendingApprovalId"]
    assert approval_id is not None

    approve_resp = await client.post(
        f"/approvals/{approval_id}/approve",
        json={"reason": "Approved issue workflow"},
        headers=admin_headers,
    )
    assert approve_resp.status_code == 200

    list_resp = await client.get("/workflows", headers=admin_headers)
    updated_run = next(r for r in list_resp.json()["runs"] if r["id"] == gh_run["id"])
    assert updated_run["status"] == "completed"


async def test_workflow_run_cancel(client: httpx.AsyncClient) -> None:
    admin_headers = await get_auth_headers(client, "administrator")
    wf_payload = {
        "name": "Cancellable Gate Workflow",
        "description": "Pauses for approval then cancelled",
        "status": "draft",
        "version": "1.0.0",
        "nodes": [
            {"id": "t1", "type": "nexusNode", "position": {"x": 0, "y": 0}, "data": {"label": "Start", "kind": "trigger"}},
            {"id": "a1", "type": "nexusNode", "position": {"x": 150, "y": 0}, "data": {"label": "Gate", "kind": "approval"}},
            {"id": "o1", "type": "nexusNode", "position": {"x": 300, "y": 0}, "data": {"label": "Done", "kind": "output"}},
        ],
        "edges": [
            {"id": "e1", "source": "t1", "target": "a1"},
            {"id": "e2", "source": "a1", "target": "o1"},
        ],
    }
    wf = (await client.post("/workflows", json=wf_payload, headers=admin_headers)).json()
    run = (await client.post(f"/workflows/{wf['id']}/run", json={}, headers=admin_headers)).json()
    assert run["status"] == "awaiting_approval"

    cancel_resp = await client.post(f"/workflows/runs/{run['id']}/cancel", headers=admin_headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
