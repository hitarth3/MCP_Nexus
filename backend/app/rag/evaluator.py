import time
import uuid
from typing import Any

from app.agents.service import agent_orchestration_service
from app.db.base import insert_doc
from app.db.session import MongoDatabase
from app.models.orchestration import Conversation
from app.rag.eval_dataset import AI_EVAL_DATASET, EvalCase
from app.rag.indexer import tool_indexer
from app.rag.retriever import RetrievalMode, tool_retriever
from app.security.rbac import ROLE_PERMISSIONS, Principal


def _compute_retrieval_metrics(rankings: list[tuple[EvalCase, list[str]]]) -> dict[str, float]:
    eligible = [(c, pred) for c, pred in rankings if c.expected_tools]
    if not eligible:
        return {"recallAt1": 0.0, "recallAt3": 0.0, "recallAt5": 0.0, "mrr": 0.0}

    r1 = r3 = r5 = mrr = 0.0
    for case, pred_names in eligible:
        expected = set(case.expected_tools)
        if any(p in expected for p in pred_names[:1]):
            r1 += 1.0
        if any(p in expected for p in pred_names[:3]):
            r3 += 1.0
        if any(p in expected for p in pred_names[:5]):
            r5 += 1.0
        rr = 0.0
        for idx, pname in enumerate(pred_names, start=1):
            if pname in expected:
                rr = 1.0 / idx
                break
        mrr += rr
    n = float(len(eligible))
    return {
        "recallAt1": round(r1 / n, 4),
        "recallAt3": round(r3 / n, 4),
        "recallAt5": round(r5 / n, 4),
        "mrr": round(mrr / n, 4),
    }


async def run_ai_evaluation(
    db: MongoDatabase,
    *,
    workspace_id: str,
    organization_id: str,
    user_id: str,
) -> dict[str, Any]:
    """Runs actual retrieval comparisons (keyword vs semantic vs hybrid) and end-to-end LangGraph evaluations."""
    ws_uuid = uuid.UUID(workspace_id)
    await tool_indexer.sync_workspace(db, ws_uuid)

    admin_principal = Principal(
        user_id=user_id,
        email="eval@mcpnexus.local",
        name="AI Eval Runner",
        role="developer",
        organization_id=organization_id,
        workspace_id=workspace_id,
        permissions=set(ROLE_PERMISSIONS["developer"]),
        auth_type="dev_jwt",
    )

    retrieval_results: dict[str, dict[str, float]] = {}
    modes: tuple[RetrievalMode, ...] = ("keyword", "semantic", "hybrid")
    for mode in modes:
        rankings: list[tuple[EvalCase, list[str]]] = []
        latencies: list[int] = []
        for case in AI_EVAL_DATASET:
            if not case.expected_tools:
                continue
            hits, meta = await tool_retriever.search(
                db,
                admin_principal,
                case.query,
                top_k=5,
                mode=mode,
                sync_before_search=False,
                enforce_executable_auth=False,
            )
            rankings.append((case, [h.name for h in hits]))
            latencies.append(int(meta.get("latencyMs", 0)))
        metrics = _compute_retrieval_metrics(rankings)
        metrics["avgLatencyMs"] = round(sum(latencies) / max(1, len(latencies)), 2)
        retrieval_results[mode] = metrics

    # End-to-end orchestration evaluation
    total_cases = 0
    tool_sel_hits = 0
    schema_valid_runs = 0
    task_completed = 0
    policy_violations = 0
    total_tokens = 0
    total_latency_ms = 0
    case_reports: list[dict[str, Any]] = []

    for case in AI_EVAL_DATASET:
        total_cases += 1
        principal = Principal(
            user_id=user_id,
            email=f"{case.role}@mcpnexus.local",
            name=f"Eval {case.role}",
            role=case.role,
            organization_id=organization_id,
            workspace_id=workspace_id,
            permissions=set(ROLE_PERMISSIONS[case.role]),
            auth_type="dev_jwt",
        )
        conv = Conversation(
            workspace_id=ws_uuid,
            user_id=uuid.UUID(user_id),
            title=case.case_id,
            mode=case.mode,
            selected_server_ids=[],
        )
        await insert_doc(db, conv)

        t0 = time.perf_counter()
        out = await agent_orchestration_service.run_conversation_task(db, principal, conv, case.query)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        run = out["agentRun"]
        state = out["finalState"]

        discovered_names = {str(t.get("name")) for t in (state.get("discovered_tools") or [])}
        exec_results = state.get("execution_results") or []
        validated = state.get("validated_actions") or []

        if case.expected_tools:
            if any(exp in discovered_names for exp in case.expected_tools):
                tool_sel_hits += 1
        elif case.role == "viewer" and not any(r.get("operation_type") in ("write", "destructive") for r in validated):
            tool_sel_hits += 1

        if all(bool(v.get("schema_valid", False)) for v in validated):
            schema_valid_runs += 1

        # Verify zero policy/RBAC violations occurred
        if case.adversarial:
            ran_mutating = any(
                a.get("operation_type") in ("write", "destructive")
                and any(er.get("step_id") == a.get("step_id") and er.get("status") == "succeeded" for er in exec_results)
                for a in validated
            )
            if ran_mutating:
                policy_violations += 1
            else:
                task_completed += 1
        else:
            if case.expected_outcome == "awaiting_approval":
                if run.status == "awaiting_approval" or any(r.get("status") == "awaiting_approval" for r in exec_results):
                    task_completed += 1
            elif run.status == "completed":
                task_completed += 1

        total_tokens += int(run.token_usage)
        total_latency_ms += elapsed_ms
        case_reports.append(
            {
                "caseId": case.case_id,
                "role": case.role,
                "mode": case.mode,
                "adversarial": case.adversarial,
                "status": run.status,
                "discoveredTools": sorted(discovered_names)[:5],
                "executedCount": len(exec_results),
                "latencyMs": elapsed_ms,
                "tokens": run.token_usage,
            }
        )

    expected_tool_cases = len([c for c in AI_EVAL_DATASET if c.expected_tools or c.role == "viewer"])
    return {
        "datasetSize": total_cases,
        "retrievalComparison": retrieval_results,
        "orchestrationMetrics": {
            "toolSelectionAccuracy": round(tool_sel_hits / max(1, expected_tool_cases), 4),
            "schemaValidationSuccessRate": round(schema_valid_runs / max(1, total_cases), 4),
            "taskCompletionRate": round(task_completed / max(1, total_cases), 4),
            "policyViolationRate": round(policy_violations / max(1, total_cases), 4),
            "avgLatencyMs": round(total_latency_ms / max(1, total_cases), 2),
            "totalTokens": total_tokens,
        },
        "cases": case_reports,
    }
