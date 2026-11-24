from typing import Any
from urllib.parse import urlparse

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import run_fastmcp

mcp = FastMCP(name="nexus-rest-api-mcp")

APPROVED_ENDPOINTS: dict[str, dict[str, str]] = {
    "gateway_health": {"method": "GET", "url": "http://127.0.0.1:8000/api/v1/health", "description": "Local MCP Nexus API health check"},
    "gateway_ready": {"method": "GET", "url": "http://127.0.0.1:8000/api/v1/ready", "description": "Local MCP Nexus API readiness check"},
}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def list_approved_endpoints() -> dict[str, Any]:
    """List allowlisted REST API endpoints registered with this MCP server."""
    return {"endpoints": [{"id": k, **v} for k, v in APPROVED_ENDPOINTS.items()]}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def invoke_approved_endpoint(endpoint_id: str) -> dict[str, Any]:
    """Execute an allowlisted HTTP endpoint without allowing arbitrary SSRF URLs."""
    spec = APPROVED_ENDPOINTS.get(endpoint_id)
    if not spec:
        raise ValueError(f"Endpoint '{endpoint_id}' is not in APPROVED_ENDPOINTS")
    parsed = urlparse(spec["url"])
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Invalid scheme")
    async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
        resp = await client.request(spec["method"], spec["url"])
        return {"endpointId": endpoint_id, "statusCode": resp.status_code, "body": resp.text[:4096]}


if __name__ == "__main__":
    run_fastmcp(mcp, default_port=8104)
