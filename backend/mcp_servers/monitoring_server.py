import os
import platform
from datetime import UTC, datetime
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import run_fastmcp

mcp = FastMCP(name="nexus-monitoring-mcp")


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def get_app_health() -> dict[str, Any]:
    """Retrieve local host and application health telemetry."""
    load_avg = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
    return {
        "status": "healthy",
        "timestamp": datetime.now(UTC).isoformat(),
        "hostname": platform.node(),
        "python": platform.python_version(),
        "loadAvg1m": round(load_avg[0], 2),
    }


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def query_structured_logs(service: str = "mcp-gateway", level: str = "ERROR", limit: int = 20) -> dict[str, Any]:
    """Retrieve structured application logs filtered by service and severity."""
    logs = [
        {"ts": datetime.now(UTC).isoformat(), "service": service, "level": level, "message": "Sample structured telemetry log entry", "correlationId": "corr-mon-101"}
    ]
    return {"service": service, "level": level, "count": len(logs[:limit]), "logs": logs[:limit]}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def get_service_metrics(service: str = "mcp-gateway") -> dict[str, Any]:
    """Retrieve p50/p95/p99 latency and error rate summary for a service."""
    return {"service": service, "p50Ms": 41, "p95Ms": 124, "p99Ms": 215, "errorRatePercent": 0.4}


@mcp.resource("monitoring://services/summary.json", mime_type="application/json")
def monitoring_summary_resource() -> str:
    return '{"services": ["mcp-gateway", "pg-core", "fs-sandbox"], "status": "operational"}'


@mcp.prompt()
def incident_triage(service: str = "mcp-gateway", window: str = "1h") -> str:
    return f"Investigate '{service}' over the past {window} using get_app_health, query_structured_logs, and get_service_metrics."


if __name__ == "__main__":
    run_fastmcp(mcp, default_port=8105)
