import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import run_fastmcp

mcp = FastMCP(name="nexus-jira-mcp")


def _jira_context() -> tuple[str, str, dict[str, str]]:
    token = os.getenv("ATLASSIAN_ACCESS_TOKEN", "").strip()
    cloud_id = os.getenv("ATLASSIAN_CLOUD_ID", "").strip()
    if not token or not cloud_id:
        raise RuntimeError(
            "Your Jira (Atlassian) account is not connected. Authorize Jira in MCP Nexus My Apps first."
        )
    base_url = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    site_url = os.getenv("ATLASSIAN_SITE_URL", "").strip()
    return base_url, site_url, headers


def _extract_adf_text(node: Any) -> str:
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        parts: list[str] = []
        if node.get("type") == "text" and isinstance(node.get("text"), str):
            parts.append(node["text"])
        for child in node.get("content") or []:
            text = _extract_adf_text(child)
            if text:
                parts.append(text)
        return " ".join(parts).strip()
    return ""


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def get_myself() -> dict[str, Any]:
    """Return the authenticated developer's Jira Cloud identity and site."""
    base_url, site_url, headers = _jira_context()
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{base_url}/myself", headers=headers)
        resp.raise_for_status()
        me = resp.json()
        return {
            "accountId": me.get("accountId"),
            "displayName": me.get("displayName"),
            "emailAddress": me.get("emailAddress"),
            "active": me.get("active"),
            "siteUrl": site_url,
        }


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def list_projects(max_results: int = 20) -> dict[str, Any]:
    """List Jira projects visible to the authenticated user."""
    base_url, site_url, headers = _jira_context()
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"{base_url}/project/search",
            params={"maxResults": max(1, min(max_results, 50))},
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
        return {
            "siteUrl": site_url,
            "projects": [
                {
                    "id": p.get("id"),
                    "key": p.get("key"),
                    "name": p.get("name"),
                    "projectTypeKey": p.get("projectTypeKey"),
                }
                for p in (data.get("values") or [])
            ],
        }


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def search_issues(jql: str = "ORDER BY updated DESC", max_results: int = 15) -> dict[str, Any]:
    """Search Jira issues using JQL on behalf of the authenticated user."""
    base_url, site_url, headers = _jira_context()
    limit = max(1, min(max_results, 50))
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{base_url}/search/jql",
            json={
                "jql": jql,
                "maxResults": limit,
                "fields": ["summary", "status", "assignee", "priority", "issuetype", "updated"],
            },
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
        issues = []
        for item in data.get("issues") or []:
            fields = item.get("fields") or {}
            issues.append(
                {
                    "key": item.get("key"),
                    "summary": fields.get("summary"),
                    "status": (fields.get("status") or {}).get("name"),
                    "issueType": (fields.get("issuetype") or {}).get("name"),
                    "priority": (fields.get("priority") or {}).get("name"),
                    "assignee": (fields.get("assignee") or {}).get("displayName"),
                    "updated": fields.get("updated"),
                }
            )
        return {"siteUrl": site_url, "jql": jql, "issues": issues}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
async def get_issue(issue_key: str) -> dict[str, Any]:
    """Fetch details for a specific Jira issue key (e.g. ENG-101)."""
    base_url, site_url, headers = _jira_context()
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{base_url}/issue/{issue_key}", headers=headers)
        resp.raise_for_status()
        item = resp.json()
        fields = item.get("fields") or {}
        return {
            "key": item.get("key"),
            "siteUrl": site_url,
            "summary": fields.get("summary"),
            "status": (fields.get("status") or {}).get("name"),
            "issueType": (fields.get("issuetype") or {}).get("name"),
            "priority": (fields.get("priority") or {}).get("name"),
            "reporter": (fields.get("reporter") or {}).get("displayName"),
            "assignee": (fields.get("assignee") or {}).get("displayName"),
            "description": _extract_adf_text(fields.get("description")),
        }


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
async def create_issue(
    project_key: str,
    summary: str,
    description: str = "",
    issue_type: str = "Task",
) -> dict[str, Any]:
    """Create a new Jira issue as the authenticated developer."""
    base_url, site_url, headers = _jira_context()
    fields: dict[str, Any] = {
        "project": {"key": project_key},
        "summary": summary,
        "issuetype": {"name": issue_type},
    }
    if description.strip():
        fields["description"] = {
            "type": "doc",
            "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": description}]}],
        }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(f"{base_url}/issue", json={"fields": fields}, headers=headers)
        resp.raise_for_status()
        created = resp.json()
        key = created.get("key")
        return {
            "created": True,
            "id": created.get("id"),
            "key": key,
            "url": f"{site_url}/browse/{key}" if site_url and key else None,
        }


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
async def add_comment(issue_key: str, body: str) -> dict[str, Any]:
    """Add a comment to a Jira issue as the authenticated developer."""
    base_url, site_url, headers = _jira_context()
    payload = {
        "body": {
            "type": "doc",
            "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": body}]}],
        }
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(f"{base_url}/issue/{issue_key}/comment", json=payload, headers=headers)
        resp.raise_for_status()
        comment = resp.json()
        return {
            "added": True,
            "issueKey": issue_key,
            "commentId": comment.get("id"),
            "author": (comment.get("author") or {}).get("displayName"),
            "siteUrl": site_url,
        }


if __name__ == "__main__":
    run_fastmcp(mcp, default_port=8107)
