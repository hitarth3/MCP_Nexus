from typing import Any


def build_example_workflows() -> list[dict[str, Any]]:
    """Three cross-server MCP workflow templates wired to MCP Nexus custom servers."""
    return [
        {
            "name": "Data Quality Investigation",
            "description": "Discovers PostgreSQL schema tables, runs read-only analytical SQL checks, and retrieves service logs to assemble a data quality report.",
            "status": "published",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "trigger-1",
                    "type": "nexusNode",
                    "position": {"x": 40, "y": 140},
                    "data": {"label": "Manual Quality Trigger", "kind": "trigger", "description": "Starts cross-server data quality audit"},
                },
                {
                    "id": "pg-schema",
                    "type": "nexusNode",
                    "position": {"x": 280, "y": 60},
                    "data": {
                        "label": "Inspect PG Schema",
                        "kind": "mcp_tool",
                        "toolName": "inspect_schema",
                        "description": "Inspect PostgreSQL tables and columns",
                        "configJson": "{\"schema_name\": \"public\"}",
                    },
                },
                {
                    "id": "pg-query",
                    "type": "nexusNode",
                    "position": {"x": 280, "y": 220},
                    "data": {
                        "label": "Query MCP Events",
                        "kind": "mcp_tool",
                        "toolName": "query_readonly",
                        "description": "Execute bounded read-only analytical query",
                        "configJson": "{\"sql\": \"SELECT server_namespace, count(*) FROM mcp_events GROUP BY 1\", \"limit\": 50}",
                    },
                },
                {
                    "id": "app-logs",
                    "type": "nexusNode",
                    "position": {"x": 540, "y": 140},
                    "data": {
                        "label": "Fetch Service Logs",
                        "kind": "mcp_tool",
                        "toolName": "query_structured_logs",
                        "description": "Inspect recent structured service error logs",
                        "configJson": "{\"service\": \"mcp-gateway\", \"level\": \"ERROR\", \"limit\": 20}",
                    },
                },
                {
                    "id": "report-transform",
                    "type": "nexusNode",
                    "position": {"x": 790, "y": 140},
                    "data": {
                        "label": "Assemble Quality Report",
                        "kind": "transform",
                        "transformScript": "{\"schema\": \"{{steps.pg-schema.output}}\", \"analytics\": \"{{steps.pg-query.output}}\", \"logs\": \"{{steps.app-logs.output}}\"}",
                    },
                },
                {
                    "id": "output-1",
                    "type": "nexusNode",
                    "position": {"x": 1040, "y": 140},
                    "data": {"label": "Quality Audit Report", "kind": "output"},
                },
            ],
            "edges": [
                {"id": "dq-e1", "source": "trigger-1", "target": "pg-schema"},
                {"id": "dq-e2", "source": "trigger-1", "target": "pg-query"},
                {"id": "dq-e3", "source": "pg-schema", "target": "app-logs"},
                {"id": "dq-e4", "source": "pg-query", "target": "app-logs"},
                {"id": "dq-e5", "source": "app-logs", "target": "report-transform"},
                {"id": "dq-e6", "source": "report-transform", "target": "output-1"},
            ],
        },
        {
            "name": "GitHub Issue Investigation",
            "description": "Retrieves open GitHub issues, inspects permitted sandbox files and service logs, drafts a follow-up update, and pauses at human approval.",
            "status": "published",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "trigger-gh",
                    "type": "nexusNode",
                    "position": {"x": 40, "y": 140},
                    "data": {"label": "Issue Triage Trigger", "kind": "trigger"},
                },
                {
                    "id": "gh-issues",
                    "type": "nexusNode",
                    "position": {"x": 270, "y": 140},
                    "data": {
                        "label": "List Open Issues",
                        "kind": "mcp_tool",
                        "toolName": "list_issues",
                        "configJson": "{\"repository\": \"nexus-platform/gateway\", \"state\": \"open\"}",
                    },
                },
                {
                    "id": "fs-search",
                    "type": "nexusNode",
                    "position": {"x": 510, "y": 60},
                    "data": {
                        "label": "Search Sandbox Files",
                        "kind": "mcp_tool",
                        "toolName": "list_directory",
                        "configJson": "{\"relative_path\": \".\"}",
                    },
                },
                {
                    "id": "mon-logs",
                    "type": "nexusNode",
                    "position": {"x": 510, "y": 220},
                    "data": {
                        "label": "Search Service Logs",
                        "kind": "mcp_tool",
                        "toolName": "query_structured_logs",
                        "configJson": "{\"service\": \"mcp-gateway\", \"level\": \"ERROR\"}",
                    },
                },
                {
                    "id": "draft-update",
                    "type": "nexusNode",
                    "position": {"x": 750, "y": 140},
                    "data": {
                        "label": "Draft Issue Update",
                        "kind": "transform",
                        "transformScript": "{\"repository\": \"nexus-platform/gateway\", \"title\": \"Automated Triage Summary\", \"body\": \"Issues, directory, and gateway logs inspected cleanly.\"}",
                    },
                },
                {
                    "id": "approval-gate",
                    "type": "nexusNode",
                    "position": {"x": 980, "y": 140},
                    "data": {
                        "label": "Approve Issue Post",
                        "kind": "approval",
                        "approvalRole": "administrator",
                    },
                },
                {
                    "id": "output-gh",
                    "type": "nexusNode",
                    "position": {"x": 1200, "y": 140},
                    "data": {"label": "Published Triage Result", "kind": "output"},
                },
            ],
            "edges": [
                {"id": "gh-e1", "source": "trigger-gh", "target": "gh-issues"},
                {"id": "gh-e2", "source": "gh-issues", "target": "fs-search"},
                {"id": "gh-e3", "source": "gh-issues", "target": "mon-logs"},
                {"id": "gh-e4", "source": "fs-search", "target": "draft-update"},
                {"id": "gh-e5", "source": "mon-logs", "target": "draft-update"},
                {"id": "gh-e6", "source": "draft-update", "target": "approval-gate"},
                {"id": "gh-e7", "source": "approval-gate", "target": "output-gh"},
            ],
        },
        {
            "name": "System Health Monitoring",
            "description": "Retrieves application health and service latency metrics concurrently, evaluates conditions, and synthesizes an incident summary.",
            "status": "published",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "trigger-sys",
                    "type": "nexusNode",
                    "position": {"x": 40, "y": 140},
                    "data": {"label": "Health Check Trigger", "kind": "trigger"},
                },
                {
                    "id": "sys-health",
                    "type": "nexusNode",
                    "position": {"x": 280, "y": 60},
                    "data": {
                        "label": "Get App Health",
                        "kind": "mcp_tool",
                        "toolName": "get_app_health",
                        "configJson": "{}",
                    },
                },
                {
                    "id": "sys-metrics",
                    "type": "nexusNode",
                    "position": {"x": 280, "y": 220},
                    "data": {
                        "label": "Get Service Metrics",
                        "kind": "mcp_tool",
                        "toolName": "get_service_metrics",
                        "configJson": "{\"service\": \"mcp-gateway\"}",
                    },
                },
                {
                    "id": "cond-degraded",
                    "type": "nexusNode",
                    "position": {"x": 540, "y": 140},
                    "data": {
                        "label": "Check Health Output",
                        "kind": "condition",
                        "conditionExpr": "steps['sys-health'] != None",
                    },
                },
                {
                    "id": "incident-summary",
                    "type": "nexusNode",
                    "position": {"x": 790, "y": 140},
                    "data": {
                        "label": "Synthesize Incident Summary",
                        "kind": "ai_agent",
                        "agentPrompt": "Summarize application health and service metrics from monitoring server",
                    },
                },
                {
                    "id": "output-sys",
                    "type": "nexusNode",
                    "position": {"x": 1040, "y": 140},
                    "data": {"label": "Incident Summary", "kind": "output"},
                },
            ],
            "edges": [
                {"id": "sh-e1", "source": "trigger-sys", "target": "sys-health"},
                {"id": "sh-e2", "source": "trigger-sys", "target": "sys-metrics"},
                {"id": "sh-e3", "source": "sys-health", "target": "cond-degraded"},
                {"id": "sh-e4", "source": "sys-metrics", "target": "cond-degraded"},
                {"id": "sh-e5", "source": "cond-degraded", "target": "incident-summary", "label": "true"},
                {"id": "sh-e6", "source": "incident-summary", "target": "output-sys"},
            ],
        },
    ]
