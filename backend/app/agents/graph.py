import json
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator
from langgraph.graph import END, START, StateGraph

from app.agents.checkpointer import agent_checkpointer
from app.agents.llm_client import (
    ResolvedLLMConfig,
    complete_json_or_text,
    parse_json_block,
    wrap_untrusted_data,
)
from app.agents.state import AgentGraphState, AgentPlan, PlannedStep, PrincipalSnapshot
from app.core.config import get_settings
from app.core.logging import get_logger, redact_sensitive
from app.db.session import MongoDatabase
from app.observability.realtime import realtime_bus
from app.rag.retriever import tool_retriever
from app.security.rbac import Principal
from app.services.execution_service import ExecutionLifecycleService

logger = get_logger(__name__)


@dataclass
class GraphRuntimeDeps:
    db: MongoDatabase
    principal: Principal
    llm_config: ResolvedLLMConfig
    agent_run_id: uuid.UUID


def _principal_to_snapshot(p: Principal) -> PrincipalSnapshot:
    return PrincipalSnapshot(
        user_id=p.user_id,
        email=p.email,
        name=p.name,
        role=p.role,
        organization_id=p.organization_id,
        workspace_id=p.workspace_id,
        permissions=sorted(p.permissions),
        client_ip=p.client_ip,
    )


def _deterministic_plan(task: str) -> AgentPlan:
    lower = task.lower()
    steps: list[PlannedStep] = []

    if any(k in lower for k in ("revenue", "postgres", "sql", "database", "table", "query", "sales", "billing", "orders")):
        steps.append(
            PlannedStep(
                step_id="step-db",
                goal="Inspect PostgreSQL schema or run read-only revenue query",
                intent_query=f"postgresql schema table query revenue {task[:120]}",
                preferred_operation="read",
                expected_outcome="Structured database table metrics or query results",
            )
        )
    if any(k in lower for k in ("log", "error", "latency", "health", "incident", "metric", "monitor", "service")):
        steps.append(
            PlannedStep(
                step_id="step-logs",
                goal="Inspect application health metrics and structured service logs",
                intent_query=f"application monitoring logs metrics health incident {task[:120]}",
                preferred_operation="read",
                expected_outcome="Service health status and recent error logs",
            )
        )
    if any(k in lower for k in ("github", "issue", "repo", "repository", "commit", "pr", "pull request")):
        steps.append(
            PlannedStep(
                step_id="step-github-read",
                goal="Inspect GitHub repository metadata, issues, or pull requests",
                intent_query=f"github repository issues pull requests metadata {task[:120]}",
                preferred_operation="read",
                expected_outcome="Related GitHub issue and repository context",
            )
        )
    if any(k in lower for k in ("csv", "profile", "anomal", "data quality", "dataset", "outlier")):
        steps.append(
            PlannedStep(
                step_id="step-analytics",
                goal="Run data profiling or anomaly detection",
                intent_query=f"analytics csv profile anomaly missing data quality {task[:120]}",
                preferred_operation="read",
                expected_outcome="Dataset quality statistics and anomaly findings",
            )
        )
    if any(k in lower for k in ("file", "directory", "folder", "read file", "search files")):
        steps.append(
            PlannedStep(
                step_id="step-files",
                goal="Read or list permitted workspace files",
                intent_query=f"filesystem list read search files {task[:120]}",
                preferred_operation="read",
                expected_outcome="Relevant file contents or directory listing",
            )
        )
    if any(k in lower for k in ("create issue", "open issue", "file an issue", "post ", "update ", "write ", "delete ", "restart ")):
        steps.append(
            PlannedStep(
                step_id="step-write",
                goal="Submit controlled state-changing MCP action (subject to policy & approval)",
                intent_query=f"create issue update write {task[:120]}",
                preferred_operation="write",
                depends_on=[s.step_id for s in steps],
                expected_outcome="Submitted write action or approval request",
            )
        )

    if not steps:
        steps.append(
            PlannedStep(
                step_id="step-primary",
                goal="Discover and execute the best matching authorized read-only MCP tool",
                intent_query=task[:200],
                preferred_operation="read",
                expected_outcome="Verified structured response from upstream MCP server",
            )
        )

    summary = f"Structured {len(steps)}-step plan: " + "; ".join(f"{s.step_id}: {s.goal}" for s in steps)
    return AgentPlan(summary=summary, steps=steps, confidence=0.88, selected_domains=[s.step_id for s in steps])


def _synthesize_args_from_schema(task: str, schema: dict[str, Any], preferred_op: str) -> dict[str, Any]:
    props = schema.get("properties") if isinstance(schema, dict) else {}
    required = schema.get("required") if isinstance(schema, dict) else []
    if not isinstance(props, dict):
        return {}
    args: dict[str, Any] = {}

    repo_match = re.search(r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", task)
    sql_match = re.search(r"(SELECT\s+[^;\"']+)", task, flags=re.IGNORECASE)
    path_match = re.search(r"((?:/|[A-Za-z0-9_.-]+/)[A-Za-z0-9_./-]+\.[a-z0-9]+)", task)

    for key, spec in props.items():
        if not isinstance(spec, dict):
            continue
        k_low = key.lower()
        ftype = str(spec.get("type", "string"))
        default_val = spec.get("default")
        enum_vals = spec.get("enum")

        if default_val is not None:
            args[key] = default_val
        elif k_low in ("query", "sql") and sql_match:
            args[key] = sql_match.group(1).strip()
        elif k_low in ("query", "sql"):
            args[key] = "SELECT table_name FROM information_schema.tables LIMIT 10" if ftype == "string" else ""
        elif k_low in ("repo", "repository") and repo_match:
            args[key] = repo_match.group(1)
        elif k_low in ("repo", "repository"):
            args[key] = "mcp-nexus/platform"
        elif k_low == "owner":
            args[key] = repo_match.group(1).split("/")[0] if repo_match else "mcp-nexus"
        elif k_low == "path" and path_match:
            args[key] = path_match.group(1)
        elif k_low == "path":
            args[key] = "."
        elif k_low in ("title", "subject"):
            args[key] = f"Automated incident follow-up: {task[:72]}"
        elif k_low in ("body", "description", "summary", "message"):
            args[key] = f"Generated from MCP Nexus AI investigation for task: {task[:180]}"
        elif k_low in ("service", "service_name"):
            args[key] = "checkout-api"
        elif k_low in ("limit", "top_k", "max_lines"):
            args[key] = 20
        elif k_low in ("severity", "level"):
            args[key] = "error" if not isinstance(enum_vals, list) or not enum_vals else enum_vals[0]
        elif k_low in ("dataset", "file_path", "csv_path"):
            args[key] = path_match.group(1) if path_match else "sample_metrics.csv"
        elif k_low == "payload" and ftype == "object":
            args[key] = {"task": task[:120], "mode": preferred_op}
        elif key in (required or []):
            if ftype == "integer":
                args[key] = 10
            elif ftype == "number":
                args[key] = 1.0
            elif ftype == "boolean":
                args[key] = False
            elif ftype == "array":
                args[key] = []
            elif ftype == "object":
                args[key] = {}
            elif isinstance(enum_vals, list) and enum_vals:
                args[key] = enum_vals[0]
            else:
                args[key] = task[:100]
    return args


def build_agent_graph(deps: GraphRuntimeDeps) -> Any:
    """Compiles the 7-agent LangGraph orchestrator consuming Pinecone RAG and Policy-governed MCP executions."""
    settings = get_settings()

    async def _emit_stage(
        state: AgentGraphState,
        stage: str,
        agent_name: str,
        status: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        stages = list(state.get("stages") or [])
        entry = {
            "stage": stage,
            "agent": agent_name,
            "status": status,
            "summary": summary,
            "details": redact_sensitive(details or {}),
        }
        stages.append(entry)
        await realtime_bus.publish(
            workspace_id=str(deps.principal.workspace_id),
            event_type="ai.agent_stage",
            payload={
                "agentRunId": str(deps.agent_run_id),
                "conversationId": state.get("conversation_id"),
                **entry,
            },
            correlation_id=str(state.get("correlation_id", "-")),
        )
        await agent_checkpointer.save_checkpoint(
            deps.db,
            workspace_id=uuid.UUID(deps.principal.workspace_id),
            agent_run_id=deps.agent_run_id,
            thread_id=str(state.get("thread_id", "")),
            node_name=agent_name,
            state={**state, "stages": stages},
            metadata={"stage": stage, "status": status},
        )
        return stages

    async def supervisor_node(state: AgentGraphState) -> dict[str, Any]:
        iteration = int(state.get("iteration", 0)) + 1
        tool_calls = int(state.get("tool_call_count", 0))
        tokens = int(state.get("token_usage", 0))
        elapsed = time.monotonic() - float(state.get("started_epoch", time.monotonic()))
        cur_status = state.get("status", "running")

        if cur_status in ("awaiting_approval", "completed", "failed", "stopped_budget"):
            return {"iteration": iteration, "next_node": "END"}

        if (
            iteration > settings.agent_recursion_limit
            or tokens >= settings.agent_max_token_budget
            or elapsed >= settings.agent_max_execution_seconds
        ):
            stages = await _emit_stage(
                state,
                "Supervisor",
                "Supervisor Agent",
                "stopped",
                f"Halted cleanly due to safety guardrail (iter={iteration}, tokens={tokens}, elapsed={elapsed:.1f}s).",
            )
            return {"iteration": iteration, "status": "stopped_budget", "next_node": "evaluator", "stages": stages}

        if not state.get("plan"):
            return {"iteration": iteration, "next_node": "planner"}
        if state.get("discovered_tools") is None:
            return {"iteration": iteration, "next_node": "discovery"}
        if state.get("validated_actions") is None:
            return {"iteration": iteration, "next_node": "schema_validator"}

        actions = state.get("validated_actions") or []
        idx = int(state.get("current_step_index", 0))
        if idx < len(actions) and tool_calls < settings.agent_max_tool_calls:
            return {"iteration": iteration, "next_node": "executor"}

        results = state.get("execution_results") or []
        has_failures = any(r.get("status") in ("failed", "denied", "timed_out") for r in results)
        if has_failures and not any(s.get("agent") == "Recovery Agent" for s in (state.get("stages") or [])):
            return {"iteration": iteration, "next_node": "recovery"}

        if not state.get("evaluation"):
            return {"iteration": iteration, "next_node": "evaluator"}

        return {"iteration": iteration, "next_node": "END"}

    async def planner_node(state: AgentGraphState) -> dict[str, Any]:
        task = str(state.get("task", ""))
        mode = str(state.get("mode", "supervised_write"))
        plan = _deterministic_plan(task)
        tokens_added = 0

        raw, used = await complete_json_or_text(
            deps.llm_config,
            system_prompt=(
                "You are the Planning Agent for MCP Nexus. Output JSON with keys "
                "'summary' (string) and 'steps' (list of objects with step_id, goal, intent_query, preferred_operation in ['read','write','destructive']). "
                "Keep plan concise; never expose hidden reasoning."
            ),
            user_prompt=f"Mode={mode}. Task: {task}",
            expect_json=True,
        )
        tokens_added += used
        parsed = parse_json_block(raw)
        if parsed and isinstance(parsed.get("steps"), list) and parsed["steps"]:
            try:
                plan = AgentPlan.model_validate(parsed)
            except Exception:
                pass

        plan_dict = plan.model_dump()
        next_state: AgentGraphState = {**state, "plan": plan_dict, "token_usage": int(state.get("token_usage", 0)) + tokens_added}
        stages = await _emit_stage(
            next_state,
            "Planning",
            "Planning Agent",
            "completed",
            plan.summary,
            {"stepCount": len(plan.steps), "provider": deps.llm_config.provider_label},
        )
        return {"plan": plan_dict, "token_usage": next_state["token_usage"], "stages": stages}

    async def discovery_node(state: AgentGraphState) -> dict[str, Any]:
        plan_dict = state.get("plan") or {}
        steps = plan_dict.get("steps") or []
        selected_servers = [s for s in (state.get("selected_server_ids") or []) if s != "all"]

        discovered_map: dict[str, dict[str, Any]] = {}
        trace: list[dict[str, Any]] = []

        for step in steps:
            q = str(step.get("intent_query") or state.get("task") or "")
            hits, meta = await tool_retriever.search(
                deps.db,
                deps.principal,
                q,
                top_k=4,
                mode="hybrid",
                server_ids=selected_servers or None,
                enforce_executable_auth=True,
            )
            trace.append(
                {
                    "stepId": step.get("step_id"),
                    "query": q[:120],
                    "mode": meta.get("mode"),
                    "latencyMs": meta.get("latencyMs"),
                    "candidates": [
                        {
                            "namespacedId": h.namespaced_id,
                            "serverName": h.server_name,
                            "score": h.score,
                            "semanticScore": h.semantic_score,
                            "lexicalScore": h.lexical_score,
                            "policyEffect": h.policy_effect,
                        }
                        for h in hits
                    ],
                }
            )
            for h in hits:
                discovered_map.setdefault(
                    h.tool_id,
                    {
                        "tool_id": h.tool_id,
                        "server_id": h.server_id,
                        "server_name": h.server_name,
                        "server_namespace": h.server_namespace,
                        "name": h.name,
                        "namespaced_id": h.namespaced_id,
                        "description": h.description,
                        "operation_type": h.operation_type,
                        "risk_level": h.risk_level,
                        "requires_approval": h.requires_approval,
                        "policy_effect": h.policy_effect,
                        "input_schema": h.input_schema,
                        "score": h.score,
                    },
                )

        discovered_list = sorted(discovered_map.values(), key=lambda x: float(x["score"]), reverse=True)
        next_state: AgentGraphState = {**state, "discovered_tools": discovered_list, "retrieval_trace": trace}
        stages = await _emit_stage(
            next_state,
            "Discovery",
            "Tool Discovery Agent",
            "completed",
            f"Retrieved {len(discovered_list)} policy-authorized MCP tools across workspace servers via hybrid Pinecone RAG.",
            {"topTools": [t["namespaced_id"] for t in discovered_list[:5]]},
        )
        return {"discovered_tools": discovered_list, "retrieval_trace": trace, "stages": stages}

    async def schema_validator_node(state: AgentGraphState) -> dict[str, Any]:
        plan_steps = (state.get("plan") or {}).get("steps") or []
        discovered = state.get("discovered_tools") or []
        trace = state.get("retrieval_trace") or []
        mode = str(state.get("mode", "supervised_write"))
        task = str(state.get("task", ""))

        by_ns = {t["namespaced_id"]: t for t in discovered}
        actions: list[dict[str, Any]] = []
        used_tool_ids: set[str] = set()
        validation_notes: list[str] = []

        for step in plan_steps:
            step_id = str(step.get("step_id", "step"))
            preferred_op = str(step.get("preferred_operation", "read"))
            step_trace = next((tr for tr in trace if tr.get("stepId") == step_id), None)
            candidate_ids = [c["namespacedId"] for c in (step_trace or {}).get("candidates", [])]

            chosen: dict[str, Any] | None = None
            for cid in candidate_ids:
                cand = by_ns.get(cid)
                if cand and cand["tool_id"] not in used_tool_ids:
                    if preferred_op == "read" and cand["operation_type"] != "read":
                        continue
                    if preferred_op == "write" and cand["operation_type"] not in ("write", "destructive"):
                        continue
                    chosen = cand
                    break
            if chosen is None:
                for cid in candidate_ids:
                    cand = by_ns.get(cid)
                    if cand and cand["tool_id"] not in used_tool_ids:
                        if preferred_op == "read" and cand["operation_type"] != "read":
                            continue
                        chosen = cand
                        break
            if chosen is None and candidate_ids:
                chosen = by_ns.get(candidate_ids[0])
            if chosen is None and discovered:
                chosen = next((t for t in discovered if t["tool_id"] not in used_tool_ids), discovered[0])

            if chosen is None:
                validation_notes.append(f"{step_id}: no authorized matching MCP tool available")
                continue

            if mode in ("read_only", "read_only_auto") and chosen["operation_type"] != "read":
                validation_notes.append(f"{chosen['namespaced_id']}: skipped because assistant is in read-only mode")
                continue

            schema = chosen.get("input_schema") or {"type": "object", "properties": {}}
            proposed_args = _synthesize_args_from_schema(task, schema, chosen["operation_type"])

            # Schema validation strictly via JSON Schema Draft 2020-12
            errors: list[str] = []
            try:
                validator = Draft202012Validator(schema)
                for err in validator.iter_errors(proposed_args):
                    errors.append(err.message)
            except Exception as exc:
                errors.append(str(exc))

            if errors:
                validation_notes.append(f"{chosen['namespaced_id']}: schema validation error: {errors[0]}")
                continue

            used_tool_ids.add(chosen["tool_id"])
            actions.append(
                {
                    "step_id": step_id,
                    "goal": step.get("goal", ""),
                    "server_id": chosen["server_id"],
                    "server_name": chosen["server_name"],
                    "tool_id": chosen["tool_id"],
                    "namespaced_id": chosen["namespaced_id"],
                    "arguments": proposed_args,
                    "operation_type": chosen["operation_type"],
                    "risk_level": chosen["risk_level"],
                    "requires_approval": chosen["requires_approval"],
                    "schema_valid": True,
                }
            )

        summary = (
            f"Validated {len(actions)} tool invocation(s) against discovered JSON Schemas."
            if actions
            else ("No executable actions validated. " + "; ".join(validation_notes))
        )
        next_state: AgentGraphState = {**state, "validated_actions": actions, "current_step_index": 0}
        stages = await _emit_stage(
            next_state,
            "Validation",
            "Schema Validation Agent",
            "completed" if actions else "warning",
            summary,
            {"validatedCount": len(actions), "notes": validation_notes},
        )
        return {"validated_actions": actions, "current_step_index": 0, "stages": stages}

    async def executor_node(state: AgentGraphState) -> dict[str, Any]:
        actions = state.get("validated_actions") or []
        idx = int(state.get("current_step_index", 0))
        results = list(state.get("execution_results") or [])
        tool_calls = int(state.get("tool_call_count", 0))

        if idx >= len(actions):
            return {"current_step_index": idx}

        action = actions[idx]
        mode = str(state.get("mode", "supervised_write"))

        if mode in ("dry_run", "plan_only"):
            results.append(
                {
                    "step_id": action["step_id"],
                    "execution_id": None,
                    "status": "dry_run_validated",
                    "server_name": action["server_name"],
                    "tool_name": action["namespaced_id"],
                    "output": {"dryRun": True, "arguments": action["arguments"]},
                    "output_summary": f"Dry run validated {action['namespaced_id']} without executing upstream call.",
                    "duration_ms": 1,
                }
            )
            next_idx = idx + 1
            next_state: AgentGraphState = {**state, "execution_results": results, "current_step_index": next_idx}
            stages = await _emit_stage(
                next_state,
                "Execution",
                "Execution Agent",
                "completed",
                f"Dry-run validated {action['namespaced_id']}.",
            )
            return {
                "execution_results": results,
                "current_step_index": next_idx,
                "tool_call_count": tool_calls + 1,
                "stages": stages,
            }

        service = ExecutionLifecycleService(deps.db, deps.principal)
        idem_key = f"agent-{deps.agent_run_id}-{action['step_id']}"
        execution, approval, denied = await service.submit_execution(
            server_id=action["server_id"],
            tool_id=action["tool_id"],
            arguments=action["arguments"],
            source="ai_assistant",
            idempotency_key=idem_key,
        )

        if approval is not None and execution.status == "awaiting_approval":
            results.append(
                {
                    "step_id": action["step_id"],
                    "execution_id": str(execution.id),
                    "approval_id": str(approval.id),
                    "status": "awaiting_approval",
                    "server_name": action["server_name"],
                    "tool_name": action["namespaced_id"],
                    "output": None,
                    "output_summary": f"Paused for human approval ({approval.risk_level} risk).",
                    "duration_ms": execution.duration_ms,
                }
            )
            paused_state: AgentGraphState = {
                **state,
                "execution_results": results,
                "current_step_index": idx,
                "tool_call_count": tool_calls + 1,
                "pending_approval_id": str(approval.id),
                "status": "awaiting_approval",
            }
            stages = await _emit_stage(
                paused_state,
                "Execution",
                "Execution Agent",
                "awaiting_approval",
                f"Suspended execution for {action['namespaced_id']} pending Approval {str(approval.id)[:8]}.",
                {"approvalId": str(approval.id), "executionId": str(execution.id)},
            )
            return {
                "execution_results": results,
                "current_step_index": idx,
                "tool_call_count": tool_calls + 1,
                "pending_approval_id": str(approval.id),
                "status": "awaiting_approval",
                "stages": stages,
            }

        status_label = "denied" if denied else execution.status
        results.append(
            {
                "step_id": action["step_id"],
                "execution_id": str(execution.id),
                "status": status_label,
                "server_name": action["server_name"],
                "tool_name": action["namespaced_id"],
                "output": execution.sanitized_output,
                "output_summary": execution.error_message
                or json.dumps(execution.sanitized_output or {}, default=str)[:220],
                "error": execution.error_message,
                "duration_ms": execution.duration_ms,
            }
        )
        next_idx = idx + 1
        next_state = {
            **state,
            "execution_results": results,
            "current_step_index": next_idx,
            "tool_call_count": tool_calls + 1,
        }
        stages = await _emit_stage(
            next_state,
            "Execution",
            "Execution Agent",
            "failed" if status_label in ("failed", "denied", "timed_out") else "completed",
            f"Executed {action['namespaced_id']} -> {status_label} ({execution.duration_ms} ms).",
            {"executionId": str(execution.id), "status": status_label},
        )
        return {
            "execution_results": results,
            "current_step_index": next_idx,
            "tool_call_count": tool_calls + 1,
            "stages": stages,
        }

    async def recovery_node(state: AgentGraphState) -> dict[str, Any]:
        results = state.get("execution_results") or []
        advice: list[str] = []
        for res in results:
            if res.get("status") == "denied":
                advice.append(
                    f"Action `{res.get('tool_name')}` was blocked by policy ({res.get('error', 'policy_denied')}). "
                    "Use read-only diagnostic tools or request policy approval from an administrator."
                )
            elif res.get("status") in ("failed", "timed_out"):
                advice.append(
                    f"Tool `{res.get('tool_name')}` failed ({res.get('error', 'upstream error')}). "
                    "Recommended next check: inspect server health in Server Details without retrying write actions automatically."
                )
        next_state: AgentGraphState = {**state, "recovery_advice": advice}
        stages = await _emit_stage(
            next_state,
            "Recovery",
            "Recovery Agent",
            "completed",
            f"Prepared {len(advice)} safe recovery recommendation(s) without repeating mutations.",
            {"recommendations": advice},
        )
        return {"recovery_advice": advice, "stages": stages}

    async def evaluator_node(state: AgentGraphState) -> dict[str, Any]:
        results = state.get("execution_results") or []
        advice = state.get("recovery_advice") or []
        task = str(state.get("task", ""))

        succeeded = [r for r in results if r.get("status") in ("succeeded", "dry_run_validated")]
        failed = [r for r in results if r.get("status") in ("failed", "denied", "timed_out")]
        source_refs = sorted({str(r.get("server_name")) for r in results if r.get("server_name")})
        exec_ids = [str(r.get("execution_id")) for r in results if r.get("execution_id")]

        lines: list[str] = []
        tokens_added = 0

        if deps.llm_config.provider_type != "deterministic" and results:
            evidence_block = wrap_untrusted_data(
                "mcp_execution_results",
                [{"tool": r.get("tool_name"), "status": r.get("status"), "output": r.get("output")} for r in results],
            )
            llm_text, used = await complete_json_or_text(
                deps.llm_config,
                system_prompt=(
                    "You are the Evaluator Agent. Summarize verified findings concisely using ONLY the supplied MCP tool outputs. "
                    "Cite server names and execution IDs. Never invent missing results."
                ),
                user_prompt=f"Task: {task}\n\n{evidence_block}",
                expect_json=False,
                max_tokens=500,
            )
            tokens_added += used
            if llm_text:
                lines.append(llm_text.strip())

        if not lines:
            if succeeded:
                lines.append(
                    f"Completed {len(succeeded)} MCP execution(s) for task \"{task[:100]}\" across {', '.join(source_refs) or 'configured servers'}."
                )
                for r in succeeded:
                    lines.append(f"- `{r['tool_name']}` ({r['server_name']}): {str(r.get('output_summary', ''))[:160]}")
            elif not results:
                lines.append("No matching authorized MCP tools could be validated for immediate execution under current policies.")
            if failed:
                lines.append(f"Encountered {len(failed)} blocked or failed step(s):")
                for r in failed:
                    lines.append(f"- `{r['tool_name']}` -> {r['status']}: {r.get('error') or 'Check server health/policy'}")
            if advice:
                lines.append("Recovery recommendations:")
                lines.extend(f"- {a}" for a in advice)

        if source_refs or exec_ids:
            lines.append("")
            lines.append(
                f"Sources: {', '.join(source_refs) if source_refs else 'None'} | "
                f"Execution IDs: {', '.join(exec_ids) if exec_ids else 'None'}"
            )

        final_text = "\n".join(lines).strip()
        eval_payload = {
            "passed": len(succeeded) > 0 and len(failed) == 0,
            "succeededCount": len(succeeded),
            "failedCount": len(failed),
            "sourceServers": source_refs,
            "executionIds": exec_ids,
        }
        next_status = "stopped_budget" if state.get("status") == "stopped_budget" else "completed"
        total_tokens = int(state.get("token_usage", 0)) + tokens_added
        next_state: AgentGraphState = {
            **state,
            "evaluation": eval_payload,
            "final_response": final_text,
            "status": next_status,
            "token_usage": total_tokens,
        }
        stages = await _emit_stage(
            next_state,
            "Evaluation",
            "Evaluator Agent",
            "completed" if eval_payload["passed"] else "warning",
            f"Evaluated {len(results)} result(s) across {len(source_refs)} server(s).",
            eval_payload,
        )
        return {
            "evaluation": eval_payload,
            "final_response": final_text,
            "status": next_status,
            "token_usage": total_tokens,
            "stages": stages,
        }

    def route_from_supervisor(state: AgentGraphState) -> str:
        target = str(state.get("next_node", "END"))
        if target == "END":
            return END
        return target

    builder: StateGraph[AgentGraphState] = StateGraph(AgentGraphState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("planner", planner_node)
    builder.add_node("discovery", discovery_node)
    builder.add_node("schema_validator", schema_validator_node)
    builder.add_node("executor", executor_node)
    builder.add_node("recovery", recovery_node)
    builder.add_node("evaluator", evaluator_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        route_from_supervisor,
        {
            "planner": "planner",
            "discovery": "discovery",
            "schema_validator": "schema_validator",
            "executor": "executor",
            "recovery": "recovery",
            "evaluator": "evaluator",
            END: END,
        },
    )
    for node_name in ("planner", "discovery", "schema_validator", "executor", "recovery", "evaluator"):
        builder.add_edge(node_name, "supervisor")

    return builder.compile()
