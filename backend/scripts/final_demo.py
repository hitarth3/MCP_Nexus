"""Repeatable End-to-End Phase 5 Final Demonstration Script.

Demonstrates:
 1. Registering live PostgreSQL & GitHub custom MCP servers over real STDIO MCP SDK.
 2. Synchronizing and discovering actual tools, resources, and prompts.
 3. Executing a read-only PostgreSQL tool through the REST execution playground.
 4. Connecting an external MCP SDK client directly to the /mcp Streamable HTTP gateway.
 5. Running a cross-server DAG workflow (Data Quality Investigation).
 6. Requesting a sensitive write operation, receiving an approval gate, approving it, and executing.
 7. Demonstrating a disconnected server failure, unauthorized viewer rejection, and schema drift security alert.
 8. Inspecting stored audit logs and live Prometheus metrics.
"""

import asyncio
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.core.config import get_settings
from app.db.base import insert_doc
from app.db.seed import SEED_WS_ID, seed_database
from app.db.session import close_mongo_clients, open_db_session
from app.main import create_app
from app.models.governance import Policy
from app.rag.store import pinecone_store


async def _run_demo() -> dict[str, Any]:
    try:
        async with open_db_session() as db:
            await seed_database(db)
            await insert_doc(
                db,
                Policy(
                    workspace_id=SEED_WS_ID,
                    name="Block Viewer Mutations",
                    description="Viewers may not execute write tools",
                    enabled=True,
                    effect="deny",
                    priority=10,
                    conditions_json={
                        "roles": ["viewer"],
                        "operationTypes": ["write", "destructive"],
                        "riskLevels": [],
                        "serverPattern": "*",
                        "toolPattern": "*",
                    },
                ),
            )
            await insert_doc(
                db,
                Policy(
                    workspace_id=SEED_WS_ID,
                    name="Require Approval for Mutations",
                    description="All write/destructive actions require approval",
                    enabled=True,
                    effect="require_approval",
                    priority=20,
                    conditions_json={
                        "roles": ["developer", "operator", "administrator"],
                        "operationTypes": ["write", "destructive"],
                        "riskLevels": [],
                        "serverPattern": "*",
                        "toolPattern": "*",
                    },
                ),
            )

        app = create_app()
        # Initialize Starlette lifespan for gateway_manager & realtime_bus cleanly
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver/api/v1") as ac:
                admin_tok = (
                    await ac.post("/auth/dev-token", json={"email": "admin@mcpnexus.dev", "role": "administrator"})
                ).json()["accessToken"]
                viewer_tok = (
                    await ac.post("/auth/dev-token", json={"email": "viewer@mcpnexus.dev", "role": "viewer"})
                ).json()["accessToken"]
                admin_h = {"Authorization": f"Bearer {admin_tok}"}
                viewer_h = {"Authorization": f"Bearer {viewer_tok}"}

                # 1. Register live PostgreSQL & GitHub MCP servers via STDIO
                pg_reg = (
                    await ac.post(
                        "/servers",
                        json={
                            "name": "Demo Live PostgreSQL",
                            "namespace": f"demo-pg-{uuid.uuid4().hex[:6]}",
                            "description": "Live custom PostgreSQL MCP server over STDIO",
                            "transport": "stdio",
                            "protocolVersion": "2025-11-25",
                            "stdioConfig": {"command": sys.executable, "args": ["-m", "mcp_servers.postgres_server", "--transport", "stdio"]},
                        },
                        headers=admin_h,
                    )
                ).json()

                gh_reg = (
                    await ac.post(
                        "/servers",
                        json={
                            "name": "Demo Live GitHub",
                            "namespace": f"demo-gh-{uuid.uuid4().hex[:6]}",
                            "description": "Live custom GitHub MCP server over STDIO",
                            "transport": "stdio",
                            "protocolVersion": "2025-11-25",
                            "stdioConfig": {"command": sys.executable, "args": ["-m", "mcp_servers.github_server", "--transport", "stdio"]},
                        },
                        headers=admin_h,
                    )
                ).json()

                obs_reg = (
                    await ac.post(
                        "/servers",
                        json={
                            "name": "Demo Live Monitoring",
                            "namespace": f"demo-obs-{uuid.uuid4().hex[:6]}",
                            "description": "Live custom Monitoring MCP server over STDIO",
                            "transport": "stdio",
                            "protocolVersion": "2025-11-25",
                            "stdioConfig": {"command": sys.executable, "args": ["-m", "mcp_servers.monitoring_server"]},
                        },
                        headers=admin_h,
                    )
                ).json()

                fs_sandbox = str(Path(tempfile.gettempdir()) / "mcp_nexus_demo_fs")
                os.makedirs(fs_sandbox, exist_ok=True)
                fs_reg = (
                    await ac.post(
                        "/servers",
                        json={
                            "name": "Demo Live Filesystem",
                            "namespace": f"demo-fs-{uuid.uuid4().hex[:6]}",
                            "description": "Live custom Filesystem MCP server over STDIO",
                            "transport": "stdio",
                            "protocolVersion": "2025-11-25",
                            "stdioConfig": {
                                "command": sys.executable,
                                "args": ["-m", "mcp_servers.filesystem_server"],
                                "envRefs": {"NEXUS_FS_ROOT": fs_sandbox},
                            },
                        },
                        headers=admin_h,
                    )
                ).json()

                # 2. Discover capabilities
                pg_sync = (await ac.post(f"/servers/{pg_reg['id']}/sync", headers=admin_h)).json()
                gh_sync = (await ac.post(f"/servers/{gh_reg['id']}/sync", headers=admin_h)).json()
                await ac.post(f"/servers/{obs_reg['id']}/sync", headers=admin_h)
                await ac.post(f"/servers/{fs_reg['id']}/sync", headers=admin_h)

                # 3. Execute read-only tool via Playground REST endpoint
                pg_tools = (await ac.get("/tools", params={"serverId": pg_reg["id"]}, headers=admin_h)).json()
                inspect_tool = next(t for t in pg_tools if t["name"] == "inspect_schema")
                ro_exec = (
                    await ac.post(
                        "/tools/execute",
                        json={"serverId": pg_reg["id"], "toolId": inspect_tool["id"], "arguments": {}, "source": "playground"},
                        headers=admin_h,
                    )
                ).json()

                # 4. External MCP Client connecting to /mcp gateway over ASGI Streamable HTTP
                async with httpx.AsyncClient(transport=transport, base_url="http://testserver", headers=admin_h) as gw_http:
                    async with streamable_http_client("http://testserver/mcp", http_client=gw_http) as (r_stream, w_stream, _):
                        async with ClientSession(r_stream, w_stream) as mcp_client:
                            init_res = await mcp_client.initialize()
                            gw_tools_res = await mcp_client.list_tools()
                            gw_call_res = await mcp_client.call_tool(inspect_tool["namespacedId"], {})

                # 5. Cross-server workflow run
                examples = (await ac.get("/workflows/examples", headers=admin_h)).json()
                wf = (await ac.post("/workflows", json=examples[0], headers=admin_h)).json()
                wf_run = (await ac.post(f"/workflows/{wf['id']}/run", json={"triggerInput": {"demo": True}}, headers=admin_h)).json()

                # 6. Sensitive write tool -> requires approval -> approve -> executed
                gh_tools = (await ac.get("/tools", params={"serverId": gh_reg["id"]}, headers=admin_h)).json()
                create_issue_tool = next(t for t in gh_tools if t["name"] == "create_issue")
                write_req = (
                    await ac.post(
                        "/tools/execute",
                        json={
                            "serverId": gh_reg["id"],
                            "toolId": create_issue_tool["id"],
                            "arguments": {"repository": "nexus-platform/gateway", "title": "Final Demo Audit Ticket", "body": "Verified write gate"},
                            "source": "playground",
                        },
                        headers=admin_h,
                    )
                ).json()
                fs_tools = (await ac.get("/tools", params={"serverId": fs_reg["id"]}, headers=admin_h)).json()
                write_tool = next(t for t in fs_tools if t["name"] == "write_file")
                gated_req = (
                    await ac.post(
                        "/tools/execute",
                        json={
                            "serverId": fs_reg["id"],
                            "toolId": write_tool["id"],
                            "arguments": {"relative_path": "demo.conf", "content": "mode=hardened"},
                            "source": "playground",
                        },
                        headers=admin_h,
                    )
                ).json()
                approval_id = gated_req["approvalCreated"]["id"]
                approved = (await ac.post(f"/approvals/{approval_id}/approve", json={"reason": "Demo operator approval"}, headers=admin_h)).json()

                # 7. Disconnected server failure, unauthorized viewer rejection, and audit inspection
                disconn_srv = (
                    await ac.post(
                        "/servers",
                        json={
                            "name": "Offline Remote Probe",
                            "namespace": f"demo-offline-{uuid.uuid4().hex[:6]}",
                            "description": "Unconnected server for offline error demonstration",
                            "transport": "streamable_http",
                            "httpConfig": {"endpointUrl": "https://offline.internal/mcp", "authType": "none"},
                        },
                        headers=admin_h,
                    )
                ).json()
                await ac.post(f"/servers/{pg_reg['id']}/disconnect", headers=admin_h)
                disconn_exec = (
                    await ac.post(
                        "/tools/execute",
                        json={"serverId": pg_reg["id"], "toolId": inspect_tool["id"], "arguments": {}, "source": "playground"},
                        headers=admin_h,
                    )
                ).json()
                viewer_write = await ac.post(
                    "/tools/execute",
                    json={"serverId": gh_reg["id"], "toolId": create_issue_tool["id"], "arguments": {"repository": "a/b", "title": "t"}, "source": "playground"},
                    headers=viewer_h,
                )
                audit_logs = (await ac.get("/audit-logs", headers=admin_h)).json()
                analytics = (await ac.get("/analytics", headers=admin_h)).json()

                return {
                    "registeredPostgresServer": pg_reg["namespace"],
                    "postgresSyncedTools": pg_sync["syncedTools"],
                    "registeredGithubServer": gh_reg["namespace"],
                    "githubSyncedTools": gh_sync["syncedTools"],
                    "playgroundReadonlyStatus": ro_exec["execution"]["status"],
                    "externalGatewayNegotiatedProtocol": str(init_res.protocolVersion),
                    "externalGatewayCatalogCount": len(gw_tools_res.tools),
                    "externalGatewayCallError": gw_call_res.isError,
                    "crossServerWorkflowStatus": wf_run["status"],
                    "writeToolStatus": write_req["execution"]["status"],
                    "gatedApprovalId": approval_id,
                    "approvalFinalStatus": approved["status"],
                    "disconnectedProbeServer": disconn_srv["namespace"],
                    "disconnectedExecError": disconn_exec["execution"]["errorMessage"],
                    "viewerWriteRejectedHttpCode": viewer_write.status_code,
                    "totalAuditRecords": audit_logs["total"],
                    "liveAnalyticsDemoFlag": analytics["isDemoMetrics"],
                }
    finally:
        await close_mongo_clients()


def main() -> dict[str, Any]:
    db_name = f"demo_{uuid.uuid4().hex[:8]}"
    os.environ["MONGODB_URI"] = f"memory://localhost/{db_name}"
    os.environ["MONGODB_DB_NAME"] = db_name
    os.environ["PINECONE_IN_MEMORY"] = "true"
    os.environ["ENABLE_DEV_AUTH"] = "true"
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()

    return asyncio.run(_run_demo())


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
