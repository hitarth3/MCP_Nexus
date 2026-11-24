import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import run_fastmcp

mcp = FastMCP(name="nexus-github-mcp")

OFFLINE_REPO = {
    "full_name": "nexus-platform/gateway",
    "default_branch": "main",
    "visibility": "private",
    "open_issues_count": 2,
    "description": "MCP Nexus Enterprise Gateway (offline local fixture; set GITHUB_TOKEN for live API)",
}


def _github_headers() -> dict[str, str]:
    token = os.getenv("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "mcp-nexus-github-mcp"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def get_repository_info(repository: str = "nexus-platform/gateway") -> dict[str, Any]:
    """Fetch repository metadata using scoped GITHUB_TOKEN or local offline fixture."""
    if not os.getenv("GITHUB_TOKEN"):
        return {**OFFLINE_REPO, "requested": repository, "mode": "offline_fixture"}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(f"https://api.github.com/repos/{repository}", headers=_github_headers())
        resp.raise_for_status()
        data = resp.json()
        return {"full_name": data["full_name"], "default_branch": data["default_branch"], "stars": data["stargazers_count"]}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def list_issues(repository: str = "nexus-platform/gateway", state: str = "open") -> dict[str, Any]:
    """List repository issues."""
    if not os.getenv("GITHUB_TOKEN"):
        return {
            "repository": repository,
            "mode": "offline_fixture",
            "issues": [
                {"number": 412, "title": "Add circuit breaker telemetry to gateway", "state": state},
                {"number": 418, "title": "Enforce schema drift SecurityEvent on tool updates", "state": state},
            ],
        }
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"https://api.github.com/repos/{repository}/issues",
            params={"state": state, "per_page": 20},
            headers=_github_headers(),
        )
        resp.raise_for_status()
        return {"repository": repository, "issues": [{"number": i["number"], "title": i["title"], "state": i["state"]} for i in resp.json()]}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def list_pull_requests(repository: str = "nexus-platform/gateway") -> dict[str, Any]:
    """List open pull requests."""
    if not os.getenv("GITHUB_TOKEN"):
        return {
            "repository": repository,
            "mode": "offline_fixture",
            "pullRequests": [{"number": 419, "title": "feat: implement universal /mcp Streamable HTTP gateway", "state": "open"}],
        }
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(f"https://api.github.com/repos/{repository}/pulls", headers=_github_headers())
        resp.raise_for_status()
        return {"repository": repository, "pullRequests": [{"number": p["number"], "title": p["title"], "state": p["state"]} for p in resp.json()]}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
async def create_issue(repository: str, title: str, body: str = "") -> dict[str, Any]:
    """Create a tracked engineering issue (controlled write tool)."""
    if not os.getenv("GITHUB_TOKEN"):
        return {"created": True, "mode": "offline_fixture", "repository": repository, "number": 420, "title": title, "body": body}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            f"https://api.github.com/repos/{repository}/issues",
            json={"title": title, "body": body},
            headers=_github_headers(),
        )
        resp.raise_for_status()
        created = resp.json()
        return {"created": True, "number": created["number"], "url": created["html_url"]}


@mcp.resource("github://nexus-platform/gateway/CODEOWNERS", mime_type="text/plain")
def codeowners_resource() -> str:
    return "* @platform-sre @core-infra\n/security/ @secops-team"


@mcp.prompt()
def pr_security_audit(repository: str = "nexus-platform/gateway", pr_number: str = "419") -> str:
    return f"Audit pull request #{pr_number} in {repository} for SSRF, secret exposure, and missing RBAC checks."


if __name__ == "__main__":
    run_fastmcp(mcp, default_port=8102)
