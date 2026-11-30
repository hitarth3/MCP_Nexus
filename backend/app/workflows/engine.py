import asyncio
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import correlation_id_ctx, get_logger, redact_sensitive
from app.db.base import find_many, find_one, insert_doc, save_doc
from app.db.session import MongoDatabase
from app.mcp.client_manager import mcp_client_manager
from app.mcp.transports import open_mcp_session
from app.models.governance import Approval
from app.models.mcp import McpResource, McpServer, McpTool
from app.models.workflow import Workflow, WorkflowRun, WorkflowStepRun
from app.observability.metrics import WORKFLOW_RUNS_TOTAL
from app.observability.realtime import realtime_bus
from app.observability.telemetry import tracer
from app.rag.retriever import tool_retriever
from app.security.approval_service import compute_execution_arguments_hash
from app.security.rbac import Principal
from app.services.execution_service import ExecutionLifecycleService
from app.workflows.expressions import evaluate_condition, evaluate_transform, resolve_templates
from app.workflows.validator import validate_workflow_graph

logger = get_logger(__name__)


class WorkflowExecutionEngine:
    """Durable cross-server DAG workflow runner with bounded concurrency, AST expressions, and HITL checkpoints."""

    async def execute_workflow(
        self,
        db: MongoDatabase,
        principal: Principal,
        workflow: Workflow,
        *,
        trigger_input: dict[str, Any] | None = None,
        max_concurrency: int | None = None,
    ) -> WorkflowRun:
        validation = validate_workflow_graph(workflow.nodes_json, workflow.edges_json)
        if not validation.valid:
            raise AppError(
                "WORKFLOW_VALIDATION_FAILED",
                "; ".join(validation.errors),
                status_code=422,
                details={"errors": validation.errors},
            )

        corr_id = correlation_id_ctx.get()
        wf_run = WorkflowRun(
            workspace_id=workflow.workspace_id,
            workflow_id=workflow.id,
            workflow_name=workflow.name,
            version=workflow.current_version,
            status="running",
            duration_ms=0,
            triggered_by=principal.name,
            trigger_input_json=trigger_input or {},
            context_json={"trigger": trigger_input or {}, "steps": {}, "completedNodeIds": [], "skippedNodeIds": []},
            output_json={},
            correlation_id=corr_id,
            started_at=datetime.now(UTC),
        )
        await insert_doc(db, wf_run)

        return await self._drive_run(db, principal, workflow, wf_run, levels=validation.levels, max_concurrency=max_concurrency)

    async def resume_after_approval(
        self,
        db: MongoDatabase,
        principal: Principal,
        approval: Approval,
        *,
        approved: bool,
        override_arguments: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> WorkflowRun | None:
        ws_uuid = uuid.UUID(principal.workspace_id)
        wf_run = await find_one(
            db,
            WorkflowRun,
            {
                "workspace_id": ws_uuid,
                "pending_approval_id": approval.id,
                "status": "awaiting_approval",
            },
        )
        if wf_run is None:
            return None

        workflow = await find_one(db, Workflow, {"id": wf_run.workflow_id})
        if workflow is None:
            raise AppError("RESOURCE_NOT_FOUND", "Workflow definition no longer exists", status_code=404)

        pending_step = await find_one(
            db,
            WorkflowStepRun,
            {
                "workflow_run_id": wf_run.id,
                "approval_id": approval.id,
                "status": "pending_approval",
            },
        )

        ctx = dict(wf_run.context_json or {})
        steps_ctx = dict(ctx.get("steps") or {})
        completed_ids = list(ctx.get("completedNodeIds") or [])

        if not approved:
            if pending_step:
                pending_step.status = "failed"
                pending_step.error_message = reason or "Rejected during approval review"
                pending_step.output_summary = f"Approval rejected ({reason or 'denied'})"
                await save_doc(db, pending_step)
            wf_run.status = "failed"
            wf_run.pending_approval_id = None
            wf_run.error_message = f"Approval {str(approval.id)[:8]} rejected"
            wf_run.completed_at = datetime.now(UTC)
            wf_run.duration_ms = int((wf_run.completed_at - wf_run.started_at).total_seconds() * 1000)
            await save_doc(db, wf_run)
            return wf_run

        if pending_step and pending_step.kind == "mcp_tool":
            service = ExecutionLifecycleService(db, principal)
            exec_row = await service.execute_approved(approval, override_arguments=override_arguments)
            step_out = {
                "executionId": str(exec_row.id),
                "status": exec_row.status,
                "output": exec_row.sanitized_output,
            }
            pending_step.execution_id = exec_row.id
            pending_step.output_json = step_out
            pending_step.status = "completed" if exec_row.status == "succeeded" else "failed"
            pending_step.output_summary = exec_row.error_message or json.dumps(exec_row.sanitized_output or {}, default=str)[:220]
            await save_doc(db, pending_step)
            steps_ctx[pending_step.node_id] = step_out
            if pending_step.status == "completed" and pending_step.node_id not in completed_ids:
                completed_ids.append(pending_step.node_id)
        elif pending_step:
            gate_out: dict[str, Any] = {"approved": True, "decidedBy": principal.name, "approvalId": str(approval.id)}
            pending_step.status = "completed"
            pending_step.output_json = gate_out
            pending_step.output_summary = f"Approved by {principal.name}"
            await save_doc(db, pending_step)
            steps_ctx[pending_step.node_id] = gate_out
            if pending_step.node_id not in completed_ids:
                completed_ids.append(pending_step.node_id)

        ctx["steps"] = steps_ctx
        ctx["completedNodeIds"] = completed_ids
        wf_run.context_json = ctx
        wf_run.pending_approval_id = None
        wf_run.status = "running"
        await save_doc(db, wf_run)

        validation = validate_workflow_graph(workflow.nodes_json, workflow.edges_json)
        return await self._drive_run(db, principal, workflow, wf_run, levels=validation.levels)

    async def cancel_run(self, db: MongoDatabase, principal: Principal, run_id: str) -> WorkflowRun:
        ws_uuid = uuid.UUID(principal.workspace_id)
        wf_run = await find_one(db, WorkflowRun, {"id": uuid.UUID(run_id), "workspace_id": ws_uuid})
        if wf_run is None:
            raise AppError("RESOURCE_NOT_FOUND", "Workflow run not found", status_code=404)
        if wf_run.status in ("completed", "failed", "cancelled"):
            return wf_run
        wf_run.status = "cancelled"
        wf_run.completed_at = datetime.now(UTC)
        wf_run.error_message = f"Cancelled by {principal.name}"
        await save_doc(db, wf_run)
        await realtime_bus.publish(
            workspace_id=principal.workspace_id,
            event_type="workflow.run_updated",
            payload={"runId": str(wf_run.id), "workflowId": str(wf_run.workflow_id), "status": "cancelled"},
            correlation_id=wf_run.correlation_id or "-",
        )
        return wf_run

    async def _drive_run(
        self,
        db: MongoDatabase,
        principal: Principal,
        workflow: Workflow,
        wf_run: WorkflowRun,
        *,
        levels: list[list[str]],
        max_concurrency: int | None = None,
    ) -> WorkflowRun:
        settings = get_settings()
        concurrency_limit = max(1, max_concurrency or settings.workflow_max_concurrency)
        node_map = {str(n["id"]): n for n in workflow.nodes_json}
        edges = workflow.edges_json
        db_lock = asyncio.Lock()
        started_monotonic = time.monotonic()

        for wave in levels:
            latest_run = await find_one(db, WorkflowRun, {"id": wf_run.id})
            if latest_run is not None:
                wf_run.status = latest_run.status
            if wf_run.status in ("cancelled", "failed", "awaiting_approval"):
                break

            ctx = dict(wf_run.context_json or {})
            completed_ids = set(ctx.get("completedNodeIds") or [])
            skipped_ids = set(ctx.get("skippedNodeIds") or [])

            pending_wave = [nid for nid in wave if nid not in completed_ids and nid not in skipped_ids]
            if not pending_wave:
                continue

            sem = asyncio.Semaphore(concurrency_limit)

            async def _run_guarded(node_id: str, wave_sem: asyncio.Semaphore = sem) -> dict[str, Any]:
                async with wave_sem:
                    return await self._execute_single_node(
                        db=db,
                        db_lock=db_lock,
                        principal=principal,
                        wf_run=wf_run,
                        node=node_map[node_id],
                        edges=edges,
                    )

            wave_results = await asyncio.gather(*[_run_guarded(nid) for nid in pending_wave])

            steps_ctx = dict(ctx.get("steps") or {})
            for res in wave_results:
                nid = str(res["node_id"])
                if res["status"] == "pending_approval":
                    wf_run.status = "awaiting_approval"
                    wf_run.pending_approval_id = uuid.UUID(str(res["approval_id"]))
                    steps_ctx[nid] = res.get("output") or {}
                elif res["status"] == "skipped":
                    skipped_ids.add(nid)
                elif res["status"] == "failed":
                    wf_run.status = "failed"
                    wf_run.error_message = str(res.get("error") or f"Step {nid} failed")
                    steps_ctx[nid] = res.get("output") or {"error": res.get("error")}
                else:
                    completed_ids.add(nid)
                    steps_ctx[nid] = res.get("output") or {}

                    if res.get("kind") == "condition":
                        branch_val = bool((res.get("output") or {}).get("result", False))
                        for edge in edges:
                            if str(edge.get("source")) == nid:
                                label = str(edge.get("label") or "").strip().lower()
                                if (label == "true" and not branch_val) or (label == "false" and branch_val):
                                    skipped_ids.add(str(edge.get("target")))

            ctx["steps"] = steps_ctx
            ctx["completedNodeIds"] = sorted(completed_ids)
            ctx["skippedNodeIds"] = sorted(skipped_ids)
            wf_run.context_json = ctx
            if any(r.get("kind") == "output" and r["status"] == "completed" for r in wave_results):
                out_step = next(r for r in wave_results if r.get("kind") == "output" and r["status"] == "completed")
                wf_run.output_json = dict(out_step.get("output") or {})

            wf_run.duration_ms = max(wf_run.duration_ms, int((time.monotonic() - started_monotonic) * 1000))
            await save_doc(db, wf_run)
            await realtime_bus.publish(
                workspace_id=principal.workspace_id,
                event_type="workflow.run_updated",
                payload={
                    "runId": str(wf_run.id),
                    "workflowId": str(wf_run.workflow_id),
                    "status": wf_run.status,
                    "completedNodes": len(completed_ids),
                },
                correlation_id=wf_run.correlation_id or "-",
            )

            if wf_run.status in ("awaiting_approval", "failed", "cancelled"):
                break

        if wf_run.status == "running":
            wf_run.status = "completed"
            wf_run.completed_at = datetime.now(UTC)
            wf_run.duration_ms = max(wf_run.duration_ms, int((time.monotonic() - started_monotonic) * 1000))
            await save_doc(db, wf_run)
            await realtime_bus.publish(
                workspace_id=principal.workspace_id,
                event_type="workflow.run_updated",
                payload={"runId": str(wf_run.id), "workflowId": str(wf_run.workflow_id), "status": "completed"},
                correlation_id=wf_run.correlation_id or "-",
            )
        WORKFLOW_RUNS_TOTAL.labels(status=wf_run.status).inc()
        return wf_run

    async def _execute_single_node(
        self,
        *,
        db: MongoDatabase,
        db_lock: asyncio.Lock,
        principal: Principal,
        wf_run: WorkflowRun,
        node: dict[str, Any],
        edges: list[dict[str, Any]],
    ) -> dict[str, Any]:
        settings = get_settings()
        nid = str(node["id"])
        data = dict(node.get("data") or {})
        kind = str(data.get("kind", "transform"))
        label = str(data.get("label", nid))
        t0 = time.perf_counter()

        async with db_lock:
            ctx = dict(wf_run.context_json or {})
            skipped = set(ctx.get("skippedNodeIds") or [])
            incoming_sources = [str(e["source"]) for e in edges if str(e.get("target")) == nid]
            if incoming_sources and all(src in skipped for src in incoming_sources):
                step_row = WorkflowStepRun(
                    workflow_run_id=wf_run.id,
                    node_id=nid,
                    node_label=label,
                    kind=kind,
                    status="completed",
                    duration_ms=0,
                    output_json={"skipped": True},
                    output_summary="Skipped inactive conditional branch",
                )
                await insert_doc(db, step_row)
                return {"node_id": nid, "kind": kind, "status": "skipped", "output": {"skipped": True}}

        step_input = _parse_config_json(data.get("configJson"))
        resolved_input = resolve_templates(step_input, ctx)
        output_data: dict[str, Any] = {}
        summary = ""
        exec_id: uuid.UUID | None = None
        approval_id: uuid.UUID | None = None
        status_label = "completed"
        err_msg: str | None = None
        attempt = 1

        span = tracer.start_span("workflow.step.execute")
        span.set_attribute("workflow.node_id", nid)
        span.set_attribute("workflow.node_kind", kind)
        try:
            if kind == "trigger":
                output_data = {"trigger": ctx.get("trigger", {}), "startedAt": wf_run.started_at.isoformat()}
                summary = "Workflow triggered"
            elif kind == "parallel":
                upstream = {src: (ctx.get("steps") or {}).get(src) for src in incoming_sources}
                output_data = {"branches": upstream}
                summary = f"Synchronized {len(incoming_sources)} branch(es)"
            elif kind == "condition":
                cond_val = evaluate_condition(data.get("conditionExpr"), ctx)
                output_data = {"result": cond_val, "expression": data.get("conditionExpr", "")}
                summary = f"Condition evaluated -> {cond_val}"
            elif kind == "transform":
                output_data = evaluate_transform(data.get("transformScript"), ctx)
                summary = f"Transformed {len(output_data)} field(s)"
            elif kind == "output":
                upstream = {src: (ctx.get("steps") or {}).get(src) for src in incoming_sources}
                output_data = {"results": resolved_input or upstream, "steps": ctx.get("steps", {})}
                summary = f"Collected outputs from {len(upstream)} step(s)"
            elif kind == "approval":
                async with db_lock:
                    appr = Approval(
                        workspace_id=wf_run.workspace_id,
                        server_name="workflow-engine",
                        tool_name=nid,
                        requested_by_user_id=uuid.UUID(principal.user_id) if principal.user_id else None,
                        requested_by=principal.name,
                        requested_by_role=principal.role,
                        correlation_id=wf_run.correlation_id or correlation_id_ctx.get(),
                        proposed_action=f"Workflow '{wf_run.workflow_name}' approval gate: {label}",
                        arguments_json=resolved_input if isinstance(resolved_input, dict) else {"step": nid},
                        arguments_hash=compute_execution_arguments_hash(
                            server_id=f"workflow:{wf_run.workflow_id}",
                            tool_id=nid,
                            arguments=resolved_input if isinstance(resolved_input, dict) else {},
                        ),
                        risk_level="high",
                        affected_resources=[wf_run.workflow_name, label],
                        status="pending",
                        expires_at=datetime.now(UTC) + timedelta(minutes=settings.approval_expiry_minutes),
                        source="workflow",
                    )
                    await insert_doc(db, appr)
                    approval_id = appr.id
                status_label = "pending_approval"
                output_data = {"approvalId": str(approval_id), "requiredRole": data.get("approvalRole", "administrator")}
                summary = f"Awaiting approval ({data.get('approvalRole', 'administrator')})"
            elif kind == "resource_reader":
                uri = str(resolve_templates(data.get("resourceUri") or "", ctx))
                async with db_lock:
                    res_row = await find_one(
                        db,
                        McpResource,
                        {"workspace_id": wf_run.workspace_id, "uri": uri},
                    )
                    if res_row:
                        srv = await find_one(db, McpServer, {"id": res_row.server_id})
                        if srv is None:
                            status_label = "failed"
                            err_msg = f"MCP server for resource '{uri}' not found"
                            summary = err_msg
                        else:
                            uid: uuid.UUID | None = None
                            try:
                                uid = uuid.UUID(principal.user_id)
                            except ValueError:
                                pass
                            content = await _read_resource_value(db, srv, res_row, user_id=uid)
                            output_data = {"uri": uri, "mimeType": res_row.mime_type, "content": content}
                            summary = f"Read MCP resource {uri}"
                    else:
                        status_label = "failed"
                        err_msg = f"MCP resource '{uri}' not found in workspace"
                        summary = err_msg
            elif kind == "mcp_tool":
                async with db_lock:
                    target_srv, target_tool = await _resolve_workflow_tool(db, wf_run.workspace_id, data)
                if target_srv is None or target_tool is None:
                    status_label = "failed"
                    err_msg = f"Target MCP tool not found ({data.get('toolId') or data.get('toolName')})"
                    summary = err_msg
                else:
                    args = resolved_input if isinstance(resolved_input, dict) else {}
                    max_attempts = (settings.workflow_max_step_retries + 1) if target_tool.operation_type == "read" else 1
                    exec_row = None
                    appr_row = None
                    denied = False
                    for try_no in range(1, max_attempts + 1):
                        attempt = try_no
                        async with db_lock:
                            svc = ExecutionLifecycleService(db, principal)
                            idem = f"wf-{wf_run.id}-{nid}-a{try_no}"
                            exec_row, appr_row, denied = await asyncio.wait_for(
                                svc.submit_execution(
                                    server_id=str(target_srv.id),
                                    tool_id=str(target_tool.id),
                                    arguments=args,
                                    source="workflow",
                                    idempotency_key=idem,
                                ),
                                timeout=settings.workflow_default_step_timeout_ms / 1000.0,
                            )
                        if appr_row is not None or exec_row.status == "succeeded" or denied:
                            break
                        if try_no < max_attempts:
                            await asyncio.sleep(0.15 * try_no)

                    assert exec_row is not None
                    exec_id = exec_row.id
                    if appr_row is not None and exec_row.status == "awaiting_approval":
                        approval_id = appr_row.id
                        status_label = "pending_approval"
                        output_data = {"approvalId": str(appr_row.id), "executionId": str(exec_row.id)}
                        summary = f"Awaiting approval for {target_tool.namespaced_id}"
                    elif denied or exec_row.status in ("failed", "timed_out"):
                        status_label = "failed"
                        err_msg = exec_row.error_message or f"Execution {exec_row.status}"
                        output_data = {"executionId": str(exec_row.id), "error": err_msg}
                        summary = err_msg
                    else:
                        output_data = {
                            "executionId": str(exec_row.id),
                            "serverName": target_srv.name,
                            "toolName": target_tool.namespaced_id,
                            "output": exec_row.sanitized_output,
                        }
                        summary = f"Executed {target_tool.namespaced_id} ({exec_row.duration_ms} ms)"
            elif kind == "ai_agent":
                prompt_text = str(resolve_templates(data.get("agentPrompt") or label, ctx))
                async with db_lock:
                    hits, _ = await tool_retriever.search(
                        db, principal, prompt_text, top_k=2, enforce_executable_auth=True
                    )
                    chosen_hit = next((h for h in hits if h.operation_type == "read"), None)
                    if chosen_hit is not None:
                        svc = ExecutionLifecycleService(db, principal)
                        exec_row, _, _ = await svc.submit_execution(
                            server_id=chosen_hit.server_id,
                            tool_id=chosen_hit.tool_id,
                            arguments={},
                            source="workflow",
                            idempotency_key=f"wf-{wf_run.id}-{nid}-agent",
                        )
                        exec_id = exec_row.id
                        output_data = {
                            "agentPrompt": prompt_text,
                            "selectedTool": chosen_hit.namespaced_id,
                            "executionId": str(exec_row.id),
                            "output": exec_row.sanitized_output,
                        }
                        summary = f"AI node ran {chosen_hit.namespaced_id}"
                    else:
                        output_data = {"agentPrompt": prompt_text, "note": "No safe read-only tool matched"}
                        summary = "AI node completed advisory pass"
        except Exception as exc:
            status_label = "failed"
            err_msg = str(exc)
            output_data = {"error": err_msg}
            summary = err_msg
        finally:
            span.end()

        dur_ms = int((time.perf_counter() - t0) * 1000)
        async with db_lock:
            step_row = WorkflowStepRun(
                workflow_run_id=wf_run.id,
                node_id=nid,
                node_label=label,
                kind=kind,
                status=status_label,
                duration_ms=dur_ms,
                execution_id=exec_id,
                approval_id=approval_id,
                input_json=redact_sensitive(resolved_input) if isinstance(resolved_input, dict) else {},
                output_json=redact_sensitive(output_data) if isinstance(output_data, dict) else {"value": output_data},
                output_summary=summary[:500],
                attempt=attempt,
                error_message=err_msg,
            )
            await insert_doc(db, step_row)

        return {
            "node_id": nid,
            "kind": kind,
            "status": status_label,
            "output": output_data,
            "approval_id": str(approval_id) if approval_id else None,
            "error": err_msg,
        }


def _parse_config_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


async def _resolve_workflow_tool(
    db: MongoDatabase, workspace_id: uuid.UUID, data: dict[str, Any]
) -> tuple[McpServer | None, McpTool | None]:
    tool_id_raw = data.get("toolId")
    server_id_raw = data.get("serverId")
    tool_name_raw = data.get("toolName")

    if tool_id_raw:
        try:
            t_uuid = uuid.UUID(str(tool_id_raw))
            tool = await find_one(db, McpTool, {"id": t_uuid, "workspace_id": workspace_id})
            if tool:
                srv = await find_one(db, McpServer, {"id": tool.server_id})
                return srv, tool
        except ValueError:
            pass

    if tool_name_raw:
        flt: dict[str, Any] = {"workspace_id": workspace_id}
        if server_id_raw:
            try:
                flt["server_id"] = uuid.UUID(str(server_id_raw))
            except ValueError:
                pass
        tools = await find_many(db, McpTool, flt)
        for t in tools:
            if t.namespaced_id == tool_name_raw or t.name == tool_name_raw:
                srv = await find_one(db, McpServer, {"id": t.server_id})
                return srv, t
    return None, None


async def _read_resource_value(
    db: MongoDatabase, server: McpServer, resource: McpResource, *, user_id: uuid.UUID | None = None
) -> str:
    env_vars, headers = await mcp_client_manager.resolve_server_credentials(
        db, server, user_id=user_id, require_user_auth=True
    )
    async with open_mcp_session(
        transport=server.transport,
        stdio_config=server.stdio_config,
        http_config=server.http_config,
        resolved_env=env_vars,
        resolved_headers=headers,
        timeout_seconds=15.0,
    ) as opened:
        result = await opened.session.read_resource(resource.uri)  # type: ignore[arg-type]
        parts = [str(getattr(c, "text", None) or getattr(c, "blob", "")) for c in result.contents]
        return "\n".join(parts)


workflow_engine = WorkflowExecutionEngine()
