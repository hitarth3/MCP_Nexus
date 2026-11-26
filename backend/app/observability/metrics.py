from fastapi import Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "mcp_nexus_http_requests_total",
    "Total HTTP requests processed by MCP Nexus API",
    ["method", "path_group", "status_code"],
)

TOOL_EXECUTIONS_TOTAL = Counter(
    "mcp_nexus_tool_executions_total",
    "Total MCP tool executions by server, operation type, terminal status, and source",
    ["server_namespace", "operation_type", "status", "source"],
)

TOOL_EXECUTION_DURATION_SECONDS = Histogram(
    "mcp_nexus_tool_execution_duration_seconds",
    "MCP tool execution latency in seconds",
    ["server_namespace", "operation_type"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0, 30.0),
)

POLICY_DECISIONS_TOTAL = Counter(
    "mcp_nexus_policy_decisions_total",
    "MCP Firewall & PolicyEngine decisions (allow, deny, require_approval)",
    ["decision", "risk_level"],
)

ACTIVE_EXECUTIONS_GAUGE = Gauge(
    "mcp_nexus_active_executions",
    "Number of currently in-flight MCP tool executions",
)

APPROVAL_WAIT_SECONDS = Histogram(
    "mcp_nexus_approval_wait_seconds",
    "Time spent waiting for operator approval decisions",
    ["outcome"],
    buckets=(1.0, 10.0, 60.0, 300.0, 900.0, 3600.0),
)

WORKFLOW_RUNS_TOTAL = Counter(
    "mcp_nexus_workflow_runs_total",
    "Workflow runs by terminal status",
    ["status"],
)

SECURITY_EVENTS_TOTAL = Counter(
    "mcp_nexus_security_events_total",
    "Security & threat detection events recorded by MCP Nexus",
    ["event_type", "severity"],
)

SERVER_HEALTH_STATUS = Gauge(
    "mcp_nexus_server_health_status",
    "Upstream MCP server health status (1=healthy, 0.5=degraded, 0=disconnected/disabled)",
    ["server_namespace"],
)


def classify_path_group(path: str) -> str:
    if path.startswith("/mcp"):
        return "/mcp"
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "v1":
        return f"/api/v1/{parts[2]}"
    return "/other"


def render_prometheus_metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
