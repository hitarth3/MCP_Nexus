import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import status

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import correlation_id_ctx, redact_sensitive
from app.db.base import find_one, insert_doc, save_doc
from app.db.session import MongoDatabase
from app.mcp.execution_router import execute_routed_tool
from app.models.execution import Execution, ExecutionEvent
from app.models.governance import Approval, SecurityEvent
from app.models.mcp import McpServer, McpTool, ProtocolMessage
from app.models.orchestration import Notification
from app.observability.metrics import (
    ACTIVE_EXECUTIONS_GAUGE,
    POLICY_DECISIONS_TOTAL,
    SECURITY_EVENTS_TOTAL,
    TOOL_EXECUTION_DURATION_SECONDS,
    TOOL_EXECUTIONS_TOTAL,
)
from app.observability.realtime import realtime_bus
from app.observability.telemetry import tracer
from app.repositories.workspace_repo import WorkspaceRepository
from app.security.approval_service import compute_execution_arguments_hash, verify_approval_for_execution
from app.security.firewall import mcp_firewall
from app.security.rbac import Principal
from app.security.threat_detector import sanitize_and_bound_output, scan_payload_for_threats
from app.services.mappers import map_approval, map_execution

VALID_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"validating", "cancelled", "failed"},
    "validating": {"awaiting_approval", "running", "failed", "cancelled"},
    "awaiting_approval": {"running", "cancelled", "timed_out", "failed"},
    "running": {"succeeded", "failed", "cancelled", "timed_out"},
    "succeeded": set(),
    "failed": set(),
    "cancelled": set(),
    "timed_out": set(),
}


class ExecutionLifecycleService:
    def __init__(self, db: MongoDatabase, principal: Principal) -> None:
        self.db = db
        self.principal = principal
        self.ws_uuid = uuid.UUID(principal.workspace_id)
        self.repo = WorkspaceRepository(db, self.ws_uuid)

    async def _transition(
        self, execution: Execution, to_status: str, message: str, meta: dict[str, Any] | None = None
    ) -> None:
        from_status = execution.status
        if to_status not in VALID_TRANSITIONS.get(from_status, set()):
            raise AppError(
                "INVALID_EXECUTION_TRANSITION",
                f"Cannot transition execution from '{from_status}' to '{to_status}'",
                status_code=status.HTTP_409_CONFLICT,
            )
        execution.status = to_status
        if to_status == "running":
            execution.started_at = datetime.now(UTC)
        if to_status in {"succeeded", "failed", "cancelled", "timed_out"}:
            execution.completed_at = datetime.now(UTC)

        await insert_doc(
            self.db,
            ExecutionEvent(
                workspace_id=self.ws_uuid,
                execution_id=execution.id,
                from_status=from_status,
                to_status=to_status,
                message=message,
                metadata_json=meta or {},
            ),
        )

    async def submit_execution(
        self,
        *,
        server_id: str,
        tool_id: str,
        arguments: dict[str, Any],
        source: str = "playground",
        idempotency_key: str | None = None,
        timeout_ms: int | None = None,
    ) -> tuple[Execution, Approval | None, bool]:
        settings = get_settings()
        corr_id = correlation_id_ctx.get()

        # Idempotency check prevents duplicate sensitive executions
        if idempotency_key:
            existing = await find_one(
                self.db,
                Execution,
                {"workspace_id": self.ws_uuid, "idempotency_key": idempotency_key},
            )
            if existing is not None:
                return existing, None, existing.policy_decision == "deny"

        try:
            srv_uuid = uuid.UUID(server_id)
            tool_uuid = uuid.UUID(tool_id)
        except ValueError as exc:
            raise AppError("INVALID_IDENTIFIER", "Invalid server or tool UUID", status_code=400) from exc

        srv = await find_one(self.db, McpServer, {"id": srv_uuid, "workspace_id": self.ws_uuid})
        tool = await find_one(
            self.db,
            McpTool,
            {"id": tool_uuid, "workspace_id": self.ws_uuid, "server_id": srv_uuid},
        )

        if srv is None or tool is None:
            raise AppError("RESOURCE_NOT_FOUND", "Target MCP server or tool not found in workspace", status_code=404)

        sanitized_args = redact_sensitive(arguments)
        args_hash = compute_execution_arguments_hash(
            server_id=str(srv.id), tool_id=str(tool.id), arguments=arguments
        )
        req_id = f"req-{uuid.uuid4().hex[:8]}"

        execution = Execution(
            workspace_id=self.ws_uuid,
            user_id=uuid.UUID(self.principal.user_id) if self.principal.auth_type != "api_client" else None,
            user_name=self.principal.name,
            server_id=srv.id,
            server_name_snapshot=srv.name,
            server_namespace_snapshot=srv.namespace,
            tool_id=tool.id,
            tool_name_snapshot=tool.name,
            request_id=req_id,
            correlation_id=corr_id,
            idempotency_key=idempotency_key,
            operation_type=tool.operation_type,
            risk_level=tool.risk_level,
            status="queued",
            policy_decision="pending",
            timeout_ms=timeout_ms or settings.default_execution_timeout_ms,
            source=source,
            arguments_hash=args_hash,
            sanitized_input=sanitized_args if isinstance(sanitized_args, dict) else {},
        )
        await insert_doc(self.db, execution)
        await insert_doc(
            self.db,
            ExecutionEvent(
                workspace_id=self.ws_uuid,
                execution_id=execution.id,
                from_status=None,
                to_status="queued",
                message="Execution queued",
            ),
        )
        await self._transition(execution, "validating", "Evaluating server availability and governance policies")

        # Server state check
        if not srv.enabled or srv.status == "disconnected":
            execution.policy_decision = "allow"
            execution.duration_ms = 10
            execution.error_message = f"MCP server '{srv.name}' is {srv.status}. Connect the server before invoking tools."
            await self._transition(execution, "failed", execution.error_message)
            await save_doc(self.db, execution)
            await self._emit_execution_event(execution)
            return execution, None, False

        # Firewall + Policy evaluation (annotations treated as advisory only)
        policies = await self.repo.list_policies()
        fw = mcp_firewall.inspect_and_authorize(
            principal=self.principal,
            server=srv,
            tool=tool,
            arguments=arguments,
            policies=policies,
            source=source,
        )
        execution.operation_type = fw.effective_operation_type
        execution.risk_level = fw.effective_risk_level
        execution.policy_decision = fw.decision
        POLICY_DECISIONS_TOTAL.labels(decision=fw.decision, risk_level=fw.effective_risk_level).inc()

        if fw.decision == "deny":
            execution.duration_ms = 8
            execution.error_message = fw.reason
            await self._transition(execution, "failed", execution.error_message)
            evt_type = fw.threat_scan.event_type if fw.threat_scan.is_suspicious else "blocked_request"
            evt_sev = fw.threat_scan.severity if fw.threat_scan.is_suspicious else fw.effective_risk_level
            sec_evt = SecurityEvent(
                workspace_id=self.ws_uuid,
                event_type=evt_type,
                severity=evt_sev,
                title=f"Firewall Blocked {tool.namespaced_id}",
                description=execution.error_message,
                actor=self.principal.email,
                server_name=srv.name,
                tool_name=tool.name,
                correlation_id=corr_id,
                action_taken="Execution blocked before dispatch",
                metadata_json={
                    "policyId": str(fw.matched_policy.id) if fw.matched_policy else "firewall_default",
                    "findings": fw.threat_scan.findings,
                },
            )
            await insert_doc(self.db, sec_evt)
            SECURITY_EVENTS_TOTAL.labels(event_type=evt_type, severity=evt_sev).inc()
            await self.repo.record_audit(
                actor=self.principal.name,
                actor_role=self.principal.role,
                action="tool.execution_blocked",
                resource_type="policy",
                resource_name=fw.matched_policy.name if fw.matched_policy else "mcp_firewall",
                outcome="denied",
                correlation_id=corr_id,
                ip_address=self.principal.client_ip,
                details={"tool": tool.namespaced_id, "eventType": evt_type},
            )
            await save_doc(self.db, execution)
            await self._emit_execution_event(execution)
            return execution, None, True

        if fw.decision == "require_approval":
            approval = Approval(
                workspace_id=self.ws_uuid,
                execution_id=execution.id,
                server_id=srv.id,
                tool_id=tool.id,
                server_name=srv.name,
                tool_name=tool.name,
                requested_by_user_id=uuid.UUID(self.principal.user_id) if self.principal.auth_type != "api_client" else None,
                requested_by=self.principal.name,
                requested_by_role=self.principal.role,
                correlation_id=corr_id,
                proposed_action=f"Execute {tool.namespaced_id} ({tool.operation_type})",
                arguments_json=sanitized_args if isinstance(sanitized_args, dict) else {},
                arguments_hash=args_hash,
                risk_level=tool.risk_level,
                affected_resources=[f"mcp://{srv.namespace}/{tool.name}"],
                status="pending",
                expires_at=datetime.now(UTC) + timedelta(minutes=settings.approval_expiry_minutes),
                source=source if source in {"playground", "workflow", "assistant", "ai_assistant"} else "playground",
            )
            await insert_doc(self.db, approval)
            await self._transition(execution, "awaiting_approval", "Awaiting operator/administrator approval")
            await insert_doc(
                self.db,
                Notification(
                    workspace_id=self.ws_uuid,
                    title="Approval Required",
                    message=f"{self.principal.name} requested {tool.namespaced_id} ({tool.risk_level} risk).",
                    severity="warning",
                    link="/approvals",
                ),
            )
            await self.repo.record_audit(
                actor=self.principal.name,
                actor_role=self.principal.role,
                action="approval.requested",
                resource_type="approval",
                resource_name=tool.namespaced_id,
                outcome="success",
                correlation_id=corr_id,
                ip_address=self.principal.client_ip,
                details={"executionId": str(execution.id)},
            )
            await save_doc(self.db, execution)
            await self._emit_execution_event(execution)
            await realtime_bus.publish(
                workspace_id=self.principal.workspace_id,
                event_type="approval.created",
                payload=map_approval(approval).model_dump(mode="json"),
                correlation_id=corr_id,
            )
            return execution, approval, False

        # Dispatch directly through live MCP execution router
        await self._transition(execution, "running", "Dispatching via MCP execution router")
        await save_doc(self.db, execution)
        routed_server_id = srv.id
        ACTIVE_EXECUTIONS_GAUGE.inc()
        try:
            with tracer.start_as_current_span("mcp.tool.execute") as span:
                span.set_attribute("mcp.server.namespace", srv.namespace)
                span.set_attribute("mcp.tool.name", tool.name)
                span.set_attribute("mcp.operation_type", execution.operation_type)
                span.set_attribute("mcp.source", source)
                outcome = await execute_routed_tool(
                    self.db,
                    server=srv,
                    tool=tool,
                    arguments=arguments,
                    timeout_ms=execution.timeout_ms,
                    user_id=execution.user_id,
                )
                execution.duration_ms = outcome.duration_ms
                if outcome.routed_server is not None:
                    routed_server_id = outcome.routed_server.id
                    execution.server_name_snapshot = outcome.routed_server.name
                    execution.server_namespace_snapshot = outcome.routed_server.namespace
                if outcome.success:
                    execution.sanitized_output = outcome.output
                    await self._transition(execution, "succeeded", "Live MCP tool invocation succeeded")
                else:
                    execution.sanitized_output = outcome.output
                    execution.error_message = outcome.error_message or "Execution failed"
                    terminal = "timed_out" if outcome.error_category == "timeout_error" else "failed"
                    await self._transition(
                        execution, terminal, f"[{outcome.error_category or 'error'}] {execution.error_message}"
                    )
                req_payload_log = outcome.request_payload or {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "tools/call",
                    "params": {"name": tool.name},
                }
                resp_payload_log = outcome.response_payload or {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": execution.error_message,
                }
                msg_status_code = outcome.status_code
                inv_success = outcome.success
        finally:
            ACTIVE_EXECUTIONS_GAUGE.dec()

        TOOL_EXECUTIONS_TOTAL.labels(
            server_namespace=execution.server_namespace_snapshot,
            operation_type=execution.operation_type,
            status=execution.status,
            source=source,
        ).inc()
        TOOL_EXECUTION_DURATION_SECONDS.labels(
            server_namespace=execution.server_namespace_snapshot,
            operation_type=execution.operation_type,
        ).observe(max(0.0, execution.duration_ms / 1000.0))

        # Threat scan + redaction + size clamp on tool output before storage or LLM/UI return
        if execution.sanitized_output is not None:
            out_scan = scan_payload_for_threats(execution.sanitized_output, context=f"tool_output:{tool.namespaced_id}")
            bounded_out, _ = sanitize_and_bound_output(execution.sanitized_output, settings.mcp_max_output_bytes)
            execution.sanitized_output = bounded_out if isinstance(bounded_out, dict) else {"value": bounded_out}
            if out_scan.is_suspicious:
                await insert_doc(
                    self.db,
                    SecurityEvent(
                        workspace_id=self.ws_uuid,
                        event_type=out_scan.event_type,
                        severity=out_scan.severity,
                        title=f"Suspicious Tool Output Redacted: {tool.namespaced_id}",
                        description="; ".join(out_scan.findings),
                        actor=self.principal.email,
                        server_name=execution.server_name_snapshot,
                        tool_name=tool.name,
                        correlation_id=corr_id,
                        action_taken="Sanitized and redacted output before persistence",
                        metadata_json={"executionId": str(execution.id)},
                    ),
                )

        await insert_doc(
            self.db,
            ProtocolMessage(
                workspace_id=self.ws_uuid,
                server_id=routed_server_id,
                request_id=req_id,
                direction="outbound",
                method="tools/call",
                transport=srv.transport,
                protocol_version=srv.protocol_version,
                duration_ms=execution.duration_ms or 0,
                status_code=msg_status_code,
                is_write_operation=tool.operation_type != "read",
                request_payload=req_payload_log,
                response_payload=resp_payload_log,
            ),
        )
        await self.repo.record_audit(
            actor=self.principal.name,
            actor_role=self.principal.role,
            action="tool.executed",
            resource_type="tool",
            resource_name=tool.namespaced_id,
            outcome="success" if inv_success else "failure",
            correlation_id=corr_id,
            ip_address=self.principal.client_ip,
            details={"executionId": str(execution.id), "durationMs": execution.duration_ms},
        )
        await save_doc(self.db, execution)
        await self._emit_execution_event(execution)
        return execution, None, False

    async def execute_approved(self, approval: Approval, override_arguments: dict[str, Any] | None = None) -> Execution:
        if not approval.execution_id:
            raise AppError("APPROVAL_MISSING_EXECUTION", "Approval is not linked to an execution", status_code=400)
        execution = await self.repo.get_execution(approval.execution_id)
        if execution is None:
            raise AppError("EXECUTION_NOT_FOUND", "Linked execution not found", status_code=404)

        args_to_check = override_arguments if override_arguments is not None else dict(execution.sanitized_input)
        valid, reason = verify_approval_for_execution(
            approval,
            server_id=str(approval.server_id or execution.server_id or ""),
            tool_id=str(approval.tool_id or execution.tool_id or ""),
            arguments=args_to_check,
        )
        if not valid:
            raise AppError("APPROVAL_VERIFICATION_FAILED", reason, status_code=status.HTTP_403_FORBIDDEN)

        approval.consumed_at = datetime.now(UTC)
        await save_doc(self.db, approval)
        await self._transition(execution, "running", f"Executing after approval by {approval.decided_by}")
        settings = get_settings()
        srv = await find_one(self.db, McpServer, {"id": execution.server_id}) if execution.server_id else None
        tool = await find_one(self.db, McpTool, {"id": execution.tool_id}) if execution.tool_id else None
        if srv is not None and not srv.enabled:
            raise AppError("SERVER_DISABLED", f"MCP server '{srv.name}' is disabled.", status_code=403)
        if srv is None or tool is None:
            raise AppError("RESOURCE_NOT_FOUND", "Target MCP server or tool no longer exists.", status_code=404)
        outcome = await execute_routed_tool(
            self.db,
            server=srv,
            tool=tool,
            arguments=args_to_check,
            timeout_ms=execution.timeout_ms,
            user_id=execution.user_id,
        )
        execution.duration_ms = outcome.duration_ms
        bounded_out, _ = sanitize_and_bound_output(outcome.output, settings.mcp_max_output_bytes)
        execution.sanitized_output = bounded_out if isinstance(bounded_out, dict) else {"value": bounded_out}
        if outcome.success:
            await self._transition(execution, "succeeded", "Approved live MCP execution completed")
        else:
            execution.error_message = outcome.error_message
            await self._transition(execution, "failed", outcome.error_message or "Approved execution failed")
        await save_doc(self.db, execution)
        await self._emit_execution_event(execution)
        return execution

    async def cancel_execution(self, execution_id: str) -> Execution:
        try:
            exec_uuid = uuid.UUID(execution_id)
        except ValueError as exc:
            raise AppError("INVALID_IDENTIFIER", "Invalid execution ID", status_code=400) from exc

        execution = await self.repo.get_execution(exec_uuid)
        if execution is None:
            raise AppError("EXECUTION_NOT_FOUND", "Execution not found", status_code=404)

        await self._transition(execution, "cancelled", f"Cancelled by {self.principal.name}")
        await self.repo.record_audit(
            actor=self.principal.name,
            actor_role=self.principal.role,
            action="execution.cancelled",
            resource_type="tool",
            resource_name=execution.tool_name_snapshot,
            correlation_id=correlation_id_ctx.get(),
            ip_address=self.principal.client_ip,
            details={"executionId": str(execution.id)},
        )
        await save_doc(self.db, execution)
        await self._emit_execution_event(execution)
        return execution

    async def _emit_execution_event(self, execution: Execution) -> None:
        await realtime_bus.publish(
            workspace_id=self.principal.workspace_id,
            event_type="execution.updated",
            payload=map_execution(execution).model_dump(mode="json"),
            correlation_id=execution.correlation_id,
        )
