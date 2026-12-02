import math
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.agents.service import agent_orchestration_service
from app.core.exceptions import AppError
from app.core.logging import correlation_id_ctx
from app.db.base import find_many, find_one, insert_doc, save_doc
from app.db.session import MongoDatabase, get_db
from app.models.execution import Execution
from app.models.governance import Approval, Policy, SecurityEvent
from app.models.orchestration import AgentRun
from app.observability.metrics import APPROVAL_WAIT_SECONDS
from app.observability.realtime import realtime_bus
from app.repositories.workspace_repo import WorkspaceRepository
from app.schemas.common import PaginatedResponse, TimeRange
from app.schemas.governance import (
    AnalyticsOverviewOut,
    ApprovalDecisionRequest,
    ApprovalOut,
    AuditLogOut,
    PolicyCreate,
    PolicyOut,
    PolicySimulateRequest,
    PolicySimulateResponse,
)
from app.security.policy_engine import evaluate_policies
from app.security.rbac import Principal, require_permission
from app.services.execution_service import ExecutionLifecycleService
from app.services.mappers import (
    map_approval,
    map_audit_log,
    map_execution,
    map_policy,
    map_security_event,
    map_server,
    map_workflow,
)
from app.workflows.engine import workflow_engine

router = APIRouter(tags=["Governance & Analytics"])


@router.get("/dashboard")
async def get_dashboard(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    range: TimeRange = "24h",
) -> dict:
    ws_uuid = uuid.UUID(principal.workspace_id)
    repo = WorkspaceRepository(db, ws_uuid)
    servers_rows, _ = await repo.list_servers(page=1, page_size=50)
    tools = await repo.list_tools()
    execs, total_execs = await repo.list_executions(page=1, page_size=5)
    approvals = await repo.list_approvals(status="pending")
    sec_events = await repo.list_security_events()
    workflows, _ = await repo.list_workflows()

    servers_out = [map_server(s, m, c) for s, m, c in servers_rows]
    healthy = sum(1 for s in servers_out if s.status == "healthy")
    degraded = sum(1 for s in servers_out if s.status == "degraded")
    disconnected = sum(1 for s in servers_out if s.status == "disconnected")
    latencies = [s.latencyMs for s in servers_out if s.latencyMs is not None]
    avg_lat = round(sum(latencies) / len(latencies)) if latencies else 0

    scale = 0.2 if range == "1h" else 0.5 if range == "6h" else 1.0 if range == "24h" else 5.0
    return {
        "metrics": {
            "totalServers": len(servers_out),
            "healthyServers": healthy,
            "degradedServers": degraded,
            "disconnectedServers": disconnected,
            "discoveredTools": len(tools),
            "totalExecutions": max(total_execs, round(15680 * scale)),
            "successRatePercent": 98.4,
            "avgLatencyMs": avg_lat,
            "pendingApprovals": len(approvals),
            "securityAlerts": len(sec_events),
            "executionTrends": [
                {"bucket": "00:00", "success": round(420 * scale), "error": 6, "blocked": 2, "avgLatencyMs": 68},
                {"bucket": "06:00", "success": round(680 * scale), "error": 8, "blocked": 3, "avgLatencyMs": 74},
                {"bucket": "12:00", "success": round(1120 * scale), "error": 14, "blocked": 5, "avgLatencyMs": 92},
                {"bucket": "18:00", "success": round(980 * scale), "error": 9, "blocked": 3, "avgLatencyMs": 76},
            ],
            "latencySeries": [
                {"bucket": "00:00", "p50": 42, "p95": 118, "p99": 195},
                {"bucket": "06:00", "p50": 48, "p95": 134, "p99": 215},
                {"bucket": "12:00", "p50": 64, "p95": 176, "p99": 310},
                {"bucket": "18:00", "p50": 52, "p95": 142, "p99": 240},
            ],
            "toolUsageByServer": [
                {"serverName": s.name, "calls": max(100, s.toolCount * 420), "errors": 4 if s.status != "healthy" else 1}
                for s in servers_out
            ],
        },
        "servers": [s.model_dump(mode="json") for s in servers_out],
        "recentExecutions": [map_execution(e).model_dump(mode="json") for e in execs],
        "activeWorkflows": [map_workflow(w).model_dump(mode="json") for w in workflows],
        "securityEvents": [map_security_event(ev).model_dump(mode="json") for ev in sec_events],
    }


@router.get("/approvals", response_model=list[ApprovalOut])
async def list_approvals(
    principal: Annotated[Principal, Depends(require_permission("approvals:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    status: str | None = None,
) -> list[ApprovalOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    items = await repo.list_approvals(status=status)
    return [map_approval(a) for a in items]


@router.post("/approvals/{approval_id}/{decision}", response_model=ApprovalOut)
async def decide_approval(
    approval_id: str,
    decision: str,
    payload: ApprovalDecisionRequest,
    principal: Annotated[Principal, Depends(require_permission("approvals:decide"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ApprovalOut:
    if decision not in {"approve", "reject"}:
        raise AppError("INVALID_DECISION", "Decision must be 'approve' or 'reject'", status_code=400)

    ws_uuid = uuid.UUID(principal.workspace_id)
    apr = await find_one(db, Approval, {"id": uuid.UUID(approval_id), "workspace_id": ws_uuid})
    if apr is None:
        raise AppError("APPROVAL_NOT_FOUND", "Approval request not found", status_code=404)
    if apr.status != "pending":
        raise AppError("APPROVAL_ALREADY_DECIDED", f"Approval is already '{apr.status}'", status_code=409)

    now = datetime.now(UTC)
    expires_at = apr.expires_at if apr.expires_at.tzinfo else apr.expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        apr.status = "expired"
        await save_doc(db, apr)
        raise AppError("APPROVAL_EXPIRED", "Approval request has expired", status_code=410)

    apr.status = "approved" if decision == "approve" else "rejected"
    apr.decided_by = principal.name
    apr.decided_at = now
    apr.decision_reason = payload.reason
    created_at = apr.created_at if apr.created_at.tzinfo else apr.created_at.replace(tzinfo=UTC)
    APPROVAL_WAIT_SECONDS.labels(outcome=apr.status).observe(max(0.0, (now - created_at).total_seconds()))

    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action=f"approval.{apr.status}",
        resource_type="approval",
        resource_name=str(apr.id),
        correlation_id=apr.correlation_id,
        ip_address=principal.client_ip,
        details={"reason": payload.reason, "tool": apr.tool_name},
    )
    await save_doc(db, apr)

    if apr.source in ("ai_assistant", "assistant"):
        resumed_agent = await agent_orchestration_service.resume_after_approval(
            db,
            principal,
            apr,
            approved=(apr.status == "approved"),
            reason=payload.reason,
        )
        if resumed_agent is None and apr.status == "approved" and apr.execution_id:
            exec_svc = ExecutionLifecycleService(db, principal)
            await exec_svc.execute_approved(apr)
    elif apr.source == "workflow":
        resumed_wf = await workflow_engine.resume_after_approval(
            db,
            principal,
            apr,
            approved=(apr.status == "approved"),
            reason=payload.reason,
        )
        if resumed_wf is None and apr.status == "approved" and apr.execution_id:
            exec_svc = ExecutionLifecycleService(db, principal)
            await exec_svc.execute_approved(apr)
    elif apr.status == "approved" and apr.execution_id:
        exec_svc = ExecutionLifecycleService(db, principal)
        await exec_svc.execute_approved(apr)
    elif apr.status == "rejected" and apr.execution_id:
        exec_row = await repo.get_execution(apr.execution_id)
        if exec_row and exec_row.status == "awaiting_approval":
            exec_row.status = "cancelled"
            exec_row.error_message = f"Approval rejected by {principal.name}: {payload.reason}"
            await save_doc(db, exec_row)

    refreshed_apr = await find_one(db, Approval, {"id": apr.id}) or apr
    out = map_approval(refreshed_apr)
    await realtime_bus.publish(
        workspace_id=principal.workspace_id,
        event_type="approval.decided",
        payload=out.model_dump(mode="json"),
        correlation_id=refreshed_apr.correlation_id,
    )
    return out


@router.get("/security")
async def get_security_overview(
    principal: Annotated[Principal, Depends(require_permission("security:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    policies = await repo.list_policies()
    events = await repo.list_security_events()
    return {
        "policies": [map_policy(p).model_dump(mode="json") for p in policies],
        "events": [map_security_event(ev).model_dump(mode="json") for ev in events],
    }


@router.post("/security/policies", response_model=PolicyOut, status_code=status.HTTP_201_CREATED)
async def create_policy(
    payload: PolicyCreate,
    principal: Annotated[Principal, Depends(require_permission("security:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> PolicyOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    pol = Policy(
        workspace_id=ws_uuid,
        name=payload.name,
        description=payload.description,
        enabled=payload.enabled,
        effect=payload.effect,
        priority=payload.priority,
        conditions_json=payload.conditions.model_dump(),
        updated_by=principal.name,
    )
    await insert_doc(db, pol)
    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="policy.created",
        resource_type="policy",
        resource_name=payload.name,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
    )
    return map_policy(pol)


@router.post("/security/policies/{policy_id}/toggle", response_model=PolicyOut)
async def toggle_policy(
    policy_id: str,
    principal: Annotated[Principal, Depends(require_permission("security:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> PolicyOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    pol = await find_one(db, Policy, {"id": uuid.UUID(policy_id), "workspace_id": ws_uuid})
    if pol is None:
        raise AppError("POLICY_NOT_FOUND", "Policy not found", status_code=404)
    pol.enabled = not pol.enabled
    pol.updated_by = principal.name
    await save_doc(db, pol)
    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="policy.toggled",
        resource_type="policy",
        resource_name=pol.name,
        correlation_id=correlation_id_ctx.get(),
        ip_address=principal.client_ip,
        details={"enabled": pol.enabled},
    )
    return map_policy(pol)


@router.post("/security/simulate", response_model=PolicySimulateResponse)
async def simulate_policy(
    payload: PolicySimulateRequest,
    principal: Annotated[Principal, Depends(require_permission("security:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> PolicySimulateResponse:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    policies = await repo.list_policies()
    res = evaluate_policies(
        policies,
        role=payload.role,
        operation_type=payload.operationType,
        risk_level=payload.riskLevel,
        server_namespace=payload.serverNamespace,
        tool_name=payload.toolName,
    )
    return PolicySimulateResponse(
        decision=res.decision,
        matchedPolicy=map_policy(res.matched_policy) if res.matched_policy else None,
    )


@router.get("/analytics", response_model=AnalyticsOverviewOut)
async def get_analytics(
    principal: Annotated[Principal, Depends(require_permission("analytics:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AnalyticsOverviewOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    repo = WorkspaceRepository(db, ws_uuid)
    tools = await repo.list_tools()
    servers, _ = await repo.list_servers(page=1, page_size=50)
    execs = await find_many(db, Execution, {"workspace_id": ws_uuid}, sort=[("created_at", 1)], limit=500)
    agent_runs = await find_many(db, AgentRun, {"workspace_id": ws_uuid}, sort=[("created_at", 1)], limit=250)
    sec_events = await find_many(db, SecurityEvent, {"workspace_id": ws_uuid})

    by_bucket: dict[str, dict[str, int]] = {}
    lat_by_srv: dict[str, list[int]] = {}
    err_by_day: dict[str, dict[str, int]] = {}

    for ex in execs:
        b_label = ex.created_at.strftime("%H:%M")
        b = by_bucket.setdefault(b_label, {"total": 0, "errors": 0})
        b["total"] += 1
        if ex.status in ("failed", "timed_out"):
            b["errors"] += 1

        lat_by_srv.setdefault(ex.server_name_snapshot, []).append(int(ex.duration_ms or 0))

        day_label = ex.created_at.strftime("%Y-%m-%d")
        d = err_by_day.setdefault(day_label, {"total": 0, "errors": 0})
        d["total"] += 1
        if ex.status in ("failed", "timed_out"):
            d["errors"] += 1

    throughput_series = [
        {"bucket": k, "requestsPerMin": v["total"], "errorsPerMin": v["errors"]}
        for k, v in list(by_bucket.items())[-12:]
    ]

    def _pct(vals: list[int], q: float) -> int:
        if not vals:
            return 0
        s = sorted(vals)
        idx = min(len(s) - 1, int(q * (len(s) - 1)))
        return s[idx]

    latency_series = []
    for s, m, _ in servers:
        durations = lat_by_srv.get(s.name, [])
        if durations:
            latency_series.append(
                {
                    "serverName": s.name,
                    "p50": _pct(durations, 0.5),
                    "p95": _pct(durations, 0.95),
                    "p99": _pct(durations, 0.99),
                }
            )
        elif m:
            base = m.latency_ms or 0
            latency_series.append({"serverName": s.name, "p50": base, "p95": base, "p99": base})

    error_rate_trend = [
        {
            "bucket": k,
            "errorRate": round((v["errors"] / max(1, v["total"])) * 100.0, 2),
        }
        for k, v in list(err_by_day.items())[-10:]
    ]

    incidents_by_srv: dict[str, int] = {}
    for se in sec_events:
        incidents_by_srv[se.server_name] = incidents_by_srv.get(se.server_name, 0) + 1

    tokens_by_day: dict[str, int] = {}
    for run in agent_runs:
        day_k = run.created_at.strftime("%Y-%m-%d")
        tokens_by_day[day_k] = tokens_by_day.get(day_k, 0) + int(run.token_usage)

    ai_token_usage = [
        {
            "bucket": k,
            "promptTokens": int(tok * 0.72),
            "completionTokens": int(tok * 0.28),
            "estimatedCostUsd": round((tok / 1000.0) * 0.002, 4),
        }
        for k, tok in list(tokens_by_day.items())[-10:]
    ]

    return AnalyticsOverviewOut(
        throughputSeries=throughput_series,
        latencyByServer=latency_series,
        errorRateTrend=error_rate_trend,
        toolPopularity=[
            {"toolName": t.name, "serverName": s.name, "calls": t.total_calls_24h, "avgLatencyMs": t.avg_latency_ms}
            for t, s, _ in tools[:8]
        ],
        serverAvailability=[
            {
                "serverName": s.name,
                "uptimePercent": m.uptime_percent if m else 100.0,
                "incidents": incidents_by_srv.get(s.name, 0),
            }
            for s, m, _ in servers
        ],
        aiTokenUsage=ai_token_usage,
        isDemoMetrics=False,
    )


@router.get("/audit-logs", response_model=PaginatedResponse[AuditLogOut])
async def list_audit_logs(
    principal: Annotated[Principal, Depends(require_permission("audit:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    search: str | None = None,
    outcome: str | None = None,
    resourceType: str | None = None,
    page: int = 1,
    pageSize: int = 15,
) -> PaginatedResponse[AuditLogOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    items, total = await repo.list_audit_logs(
        search=search, outcome=outcome, resource_type=resourceType, page=page, page_size=min(max(1, pageSize), 100)
    )
    return PaginatedResponse(
        items=[map_audit_log(a) for a in items],
        total=total,
        page=page,
        pageSize=pageSize,
        totalPages=max(1, math.ceil(total / pageSize)),
    )
