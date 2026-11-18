from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import OperationType, RiskLevel, UserRole


class ToolExecuteRequest(BaseModel):
    serverId: str
    toolId: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    source: str = "playground"
    idempotencyKey: str | None = Field(default=None, max_length=128)
    timeoutMs: int | None = Field(default=None, ge=500, le=300000)


class ExecutionOut(BaseModel):
    id: str
    requestId: str
    correlationId: str
    userId: str
    userName: str
    serverId: str
    serverName: str
    toolId: str
    toolName: str
    operationType: OperationType
    riskLevel: RiskLevel
    status: str
    lifecycleStatus: str
    policyDecision: str
    durationMs: int | None = None
    timestamp: datetime
    sanitizedInput: dict[str, Any]
    sanitizedOutput: dict[str, Any] | None = None
    errorMessage: str | None = None
    source: str


class ExecutionEventOut(BaseModel):
    id: str
    executionId: str
    fromStatus: str | None
    toStatus: str
    message: str
    occurredAt: datetime


class ApprovalOut(BaseModel):
    id: str
    executionId: str | None = None
    correlationId: str
    requestedBy: str
    requestedByRole: UserRole
    serverId: str
    serverName: str
    toolId: str
    toolName: str
    proposedAction: str
    arguments: dict[str, Any]
    argumentsHash: str
    riskLevel: RiskLevel
    affectedResources: list[str]
    status: str
    createdAt: datetime
    expiresAt: datetime
    decidedBy: str | None = None
    decidedAt: datetime | None = None
    decisionReason: str | None = None
    source: str


class ApprovalDecisionRequest(BaseModel):
    reason: str = Field(default="Reviewed via Governance Console", max_length=500)


class ToolExecuteResponse(BaseModel):
    execution: ExecutionOut
    approvalCreated: ApprovalOut | None = None
    blocked: bool = False


class PolicyConditions(BaseModel):
    serverPattern: str = "*"
    toolPattern: str = "*"
    roles: list[UserRole]
    operationTypes: list[OperationType]
    riskLevels: list[RiskLevel]


class PolicyCreate(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=3, max_length=500)
    enabled: bool = True
    effect: str = Field(pattern=r"^(allow|deny|require_approval)$")
    priority: int = Field(default=50, ge=1, le=999)
    conditions: PolicyConditions


class PolicyOut(BaseModel):
    id: str
    name: str
    description: str
    enabled: bool
    effect: str
    priority: int
    conditions: PolicyConditions
    updatedAt: datetime
    updatedBy: str


class PolicySimulateRequest(BaseModel):
    role: UserRole
    operationType: OperationType
    riskLevel: RiskLevel
    serverNamespace: str = "*"
    toolName: str = "*"


class PolicySimulateResponse(BaseModel):
    decision: str
    matchedPolicy: PolicyOut | None = None


class SecurityEventOut(BaseModel):
    id: str
    type: str
    severity: RiskLevel
    title: str
    description: str
    actor: str
    serverName: str
    toolName: str | None = None
    timestamp: datetime
    correlationId: str
    actionTaken: str
    metadata: dict[str, Any]


class AuditLogOut(BaseModel):
    id: str
    timestamp: datetime
    actor: str
    actorRole: UserRole
    action: str
    resourceType: str
    resourceName: str
    outcome: str
    correlationId: str
    ipAddress: str
    details: dict[str, Any]


class DashboardMetricsOut(BaseModel):
    totalServers: int
    healthyServers: int
    degradedServers: int
    disconnectedServers: int
    discoveredTools: int
    totalExecutions: int
    successRatePercent: float
    avgLatencyMs: int
    pendingApprovals: int
    securityAlerts: int
    executionTrends: list[dict[str, Any]]
    latencySeries: list[dict[str, Any]]
    toolUsageByServer: list[dict[str, Any]]


class AnalyticsOverviewOut(BaseModel):
    throughputSeries: list[dict[str, Any]]
    latencyByServer: list[dict[str, Any]]
    errorRateTrend: list[dict[str, Any]]
    toolPopularity: list[dict[str, Any]]
    serverAvailability: list[dict[str, Any]]
    aiTokenUsage: list[dict[str, Any]]
    isDemoMetrics: bool = False
