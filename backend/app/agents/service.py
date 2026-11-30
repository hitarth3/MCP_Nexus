import time
import uuid
from datetime import UTC, datetime
from typing import Any

from app.agents.checkpointer import agent_checkpointer
from app.agents.graph import GraphRuntimeDeps, _principal_to_snapshot, build_agent_graph
from app.agents.llm_client import resolve_workspace_llm
from app.agents.state import AgentGraphState
from app.core.logging import correlation_id_ctx, get_logger
from app.db.base import find_one, insert_doc, save_doc
from app.db.session import MongoDatabase
from app.models.governance import Approval
from app.models.orchestration import AgentRun, Conversation, Message
from app.observability.realtime import realtime_bus
from app.security.rbac import Principal
from app.services.execution_service import ExecutionLifecycleService

logger = get_logger(__name__)


class AgentOrchestrationService:
    """Runs and resumes stateful LangGraph multi-agent orchestration backed by MongoDB checkpoints."""

    async def run_conversation_task(
        self,
        db: MongoDatabase,
        principal: Principal,
        conversation: Conversation,
        user_prompt: str,
        *,
        provider_name: str | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        ws_uuid = uuid.UUID(principal.workspace_id)
        corr_id = correlation_id_ctx.get()

        llm_cfg = await resolve_workspace_llm(db, ws_uuid, preferred_name=provider_name)

        agent_run = AgentRun(
            workspace_id=ws_uuid,
            conversation_id=conversation.id,
            status="running",
            task_prompt=user_prompt,
            model_provider=llm_cfg.provider_label,
            stages_json=[],
            retrieval_trace=[],
            plan_json={},
            correlation_id=corr_id,
            token_usage=0,
            is_mock_orchestrator=False,
        )
        await insert_doc(db, agent_run)

        initial_state: AgentGraphState = {
            "agent_run_id": str(agent_run.id),
            "workspace_id": principal.workspace_id,
            "conversation_id": str(conversation.id),
            "thread_id": f"conv-{conversation.id}",
            "correlation_id": corr_id,
            "task": user_prompt,
            "mode": conversation.mode,
            "selected_server_ids": list(conversation.selected_server_ids or []),
            "provider_name": llm_cfg.provider_label,
            "principal": _principal_to_snapshot(principal),
            "iteration": 0,
            "tool_call_count": 0,
            "token_usage": 0,
            "started_epoch": time.monotonic(),
            "current_step_index": 0,
            "execution_results": [],
            "stages": [],
            "status": "running",
        }

        deps = GraphRuntimeDeps(db=db, principal=principal, llm_config=llm_cfg, agent_run_id=agent_run.id)
        compiled = build_agent_graph(deps)
        final_state: dict[str, Any] = await compiled.ainvoke(initial_state)

        latency_ms = int((time.perf_counter() - started) * 1000)
        final_status = str(final_state.get("status", "completed"))
        pending_approval_raw = final_state.get("pending_approval_id")
        pending_approval_uuid = uuid.UUID(pending_approval_raw) if pending_approval_raw else None

        agent_run.status = final_status
        agent_run.stages_json = list(final_state.get("stages") or [])
        agent_run.retrieval_trace = list(final_state.get("retrieval_trace") or [])
        agent_run.plan_json = dict(final_state.get("plan") or {})
        agent_run.pending_approval_id = pending_approval_uuid
        agent_run.token_usage = int(final_state.get("token_usage", 0))
        agent_run.latency_ms = latency_ms

        plan_steps = (final_state.get("plan") or {}).get("steps") or []
        discovered_tools = final_state.get("discovered_tools") or []
        exec_results = final_state.get("execution_results") or []

        if final_status == "awaiting_approval":
            assistant_text = (
                f"Execution paused for human approval (Approval ID: {pending_approval_raw}). "
                "Approve or reject the request in Governance -> Approvals to resume this task."
            )
        else:
            assistant_text = str(final_state.get("final_response") or "Orchestration finished.")

        assistant_msg = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=assistant_text,
            metadata_json={
                "agentRunId": str(agent_run.id),
                "status": final_status,
                "modelProvider": llm_cfg.provider_label,
                "plan": [f"{s.get('step_id')}: {s.get('goal')}" for s in plan_steps],
                "selectedTools": [t.get("namespaced_id") for t in discovered_tools[:6]],
                "retrievalTrace": agent_run.retrieval_trace,
                "executionResults": exec_results,
                "stages": agent_run.stages_json,
                "pendingApprovalId": pending_approval_raw,
                "tokenUsage": agent_run.token_usage,
                "latencyMs": latency_ms,
                "isMockOrchestrator": False,
            },
            created_at=datetime.now(UTC),
        )
        await insert_doc(db, assistant_msg)
        await save_doc(db, agent_run)

        return {
            "agentRun": agent_run,
            "assistantMessage": assistant_msg,
            "finalState": final_state,
        }

    async def resume_after_approval(
        self,
        db: MongoDatabase,
        principal: Principal,
        approval: Approval,
        *,
        approved: bool,
        override_arguments: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> AgentRun | None:
        """Resumes a suspended LangGraph AgentRun cleanly once its pending Approval is decided."""
        ws_uuid = uuid.UUID(principal.workspace_id)
        agent_run = await find_one(
            db,
            AgentRun,
            {
                "workspace_id": ws_uuid,
                "pending_approval_id": approval.id,
                "status": "awaiting_approval",
            },
        )
        if agent_run is None:
            return None

        ckpt = await agent_checkpointer.get_latest_checkpoint(
            db, workspace_id=ws_uuid, agent_run_id=agent_run.id
        )
        saved_state: dict[str, Any] = dict(ckpt.state_json) if ckpt else {}
        results = list(saved_state.get("execution_results") or [])

        if not approved:
            agent_run.status = "completed"
            agent_run.pending_approval_id = None
            agent_run.stages_json = [
                *list(agent_run.stages_json or []),
                {
                    "stage": "Evaluation",
                    "agent": "Evaluator Agent",
                    "status": "warning",
                    "summary": f"Approval {str(approval.id)[:8]} rejected ({reason or 'rejected by reviewer'}); halted without mutation.",
                    "details": {"approvalId": str(approval.id), "approved": False},
                },
            ]
            msg = Message(
                conversation_id=agent_run.conversation_id,
                role="assistant",
                content=f"Approval request `{str(approval.id)[:8]}` for `{approval.tool_name}` was rejected. Execution halted cleanly with no changes made.",
                metadata_json={"agentRunId": str(agent_run.id), "approvalId": str(approval.id), "status": "rejected"},
                created_at=datetime.now(UTC),
            )
            await insert_doc(db, msg)
            await save_doc(db, agent_run)
            return agent_run

        service = ExecutionLifecycleService(db, principal)
        execution = await service.execute_approved(approval, override_arguments=override_arguments)

        # Update pending execution entry & advance step index before resuming LangGraph
        updated_results: list[dict[str, Any]] = []
        replaced = False
        for item in results:
            if item.get("approval_id") == str(approval.id):
                updated_results.append(
                    {
                        **item,
                        "execution_id": str(execution.id),
                        "status": execution.status,
                        "output": execution.sanitized_output,
                        "output_summary": execution.error_message
                        or str(execution.sanitized_output or "")[:200],
                        "error": execution.error_message,
                        "duration_ms": execution.duration_ms,
                    }
                )
                replaced = True
            else:
                updated_results.append(item)
        if not replaced:
            updated_results.append(
                {
                    "step_id": "approved-step",
                    "execution_id": str(execution.id),
                    "approval_id": str(approval.id),
                    "status": execution.status,
                    "server_name": approval.server_name,
                    "tool_name": approval.tool_name,
                    "output": execution.sanitized_output,
                    "output_summary": str(execution.sanitized_output or "")[:200],
                    "error": execution.error_message,
                    "duration_ms": execution.duration_ms,
                }
            )

        llm_cfg = await resolve_workspace_llm(db, ws_uuid)
        resumed_state: AgentGraphState = {
            "agent_run_id": str(agent_run.id),
            "workspace_id": principal.workspace_id,
            "conversation_id": str(agent_run.conversation_id),
            "thread_id": str(saved_state.get("thread_id", f"conv-{agent_run.conversation_id}")),
            "correlation_id": agent_run.correlation_id,
            "task": agent_run.task_prompt,
            "mode": str(saved_state.get("mode", "supervised_write")),
            "selected_server_ids": list(saved_state.get("selected_server_ids") or []),
            "provider_name": llm_cfg.provider_label,
            "principal": _principal_to_snapshot(principal),
            "iteration": int(saved_state.get("iteration", 0)),
            "tool_call_count": int(saved_state.get("tool_call_count", 0)),
            "token_usage": int(saved_state.get("token_usage", agent_run.token_usage)),
            "plan": dict(saved_state.get("plan") or agent_run.plan_json or {}),
            "discovered_tools": list(saved_state.get("discovered_tools") or []),
            "retrieval_trace": list(saved_state.get("retrieval_trace") or agent_run.retrieval_trace or []),
            "validated_actions": list(saved_state.get("validated_actions") or []),
            "stages": list(saved_state.get("stages") or agent_run.stages_json or []),
            "execution_results": updated_results,
            "current_step_index": int(saved_state.get("current_step_index", 0)) + 1,
            "pending_approval_id": None,
            "status": "running",
            "started_epoch": time.monotonic(),
        }
        deps = GraphRuntimeDeps(db=db, principal=principal, llm_config=llm_cfg, agent_run_id=agent_run.id)
        compiled = build_agent_graph(deps)
        final_state: dict[str, Any] = await compiled.ainvoke(resumed_state)

        agent_run.status = str(final_state.get("status", "completed"))
        agent_run.pending_approval_id = (
            uuid.UUID(final_state["pending_approval_id"]) if final_state.get("pending_approval_id") else None
        )
        agent_run.stages_json = list(final_state.get("stages") or [])
        agent_run.token_usage = int(final_state.get("token_usage", agent_run.token_usage))

        msg = Message(
            conversation_id=agent_run.conversation_id,
            role="assistant",
            content=str(final_state.get("final_response") or f"Resumed approved action `{approval.tool_name}`."),
            metadata_json={
                "agentRunId": str(agent_run.id),
                "resumedFromApprovalId": str(approval.id),
                "executionResults": final_state.get("execution_results", []),
                "stages": agent_run.stages_json,
                "status": agent_run.status,
            },
            created_at=datetime.now(UTC),
        )
        await insert_doc(db, msg)
        await save_doc(db, agent_run)
        await realtime_bus.publish(
            workspace_id=principal.workspace_id,
            event_type="ai.agent_resumed",
            payload={"agentRunId": str(agent_run.id), "approvalId": str(approval.id), "status": agent_run.status},
            correlation_id=agent_run.correlation_id or "-",
        )
        return agent_run


agent_orchestration_service = AgentOrchestrationService()
