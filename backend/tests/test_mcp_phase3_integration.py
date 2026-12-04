import asyncio
import os
import socket
import sys
from pathlib import Path

import httpx
import pytest
import uvicorn
from mcp import ClientSession, types
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError

from app.core.config import Settings
from app.main import create_app
from app.mcp.security import validate_stdio_command, validate_upstream_http_url
from tests.conftest import get_auth_headers

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_ssrf_and_stdio_security_validators() -> None:
    s = Settings(mcp_allow_local_http_upstreams=False, mcp_allowed_http_hosts=["api.example.com"])
    with pytest.raises(ValueError):
        validate_upstream_http_url("http://169.254.169.254/latest/meta-data", s)
    with pytest.raises(ValueError):
        validate_upstream_http_url("file:///etc/passwd", s)
    with pytest.raises(ValueError):
        validate_upstream_http_url("http://127.0.0.1:8000/mcp", s)
    assert validate_upstream_http_url("https://api.example.com/mcp", s) == "https://api.example.com/mcp"

    with pytest.raises(ValueError):
        validate_stdio_command("bash", ["-c", "id"])
    with pytest.raises(ValueError):
        validate_stdio_command("python3", ["-m", "foo; rm -rf /"])
    validate_stdio_command(sys.executable, ["-m", "mcp_servers.analytics_server"])


async def test_custom_mcp_servers_over_real_stdio_sdk(tmp_path: Path) -> None:
    env = {**os.environ, "PYTHONPATH": str(BACKEND_DIR), "NEXUS_FS_ROOT": str(tmp_path)}

    # 1. PostgreSQL MCP server (read-only SQL + resource + prompt)
    pg_params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_servers.postgres_server"], env=env)
    async with stdio_client(pg_params) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            assert {"inspect_schema", "query_readonly", "analyze_table_stats"} <= names

            res = await session.call_tool("query_readonly", {"sql": "SELECT server_namespace, duration_ms FROM mcp_events"})
            assert not res.isError
            bad = await session.call_tool("query_readonly", {"sql": "DROP TABLE mcp_events;"})
            assert bad.isError

            resources = await session.list_resources()
            assert any(str(x.uri).startswith("postgres://") for x in resources.resources)
            read_r = await session.read_resource("postgres://prod-replica/public/schema.sql")  # type: ignore[arg-type]
            assert "CREATE TABLE mcp_events" in read_r.contents[0].text  # type: ignore[union-attr]

            prompt = await session.get_prompt("optimize_postgres_query", {"table_name": "mcp_events"})
            assert "mcp_events" in prompt.messages[0].content.text  # type: ignore[union-attr]

    # 2. Filesystem MCP server (write, read, path traversal protection)
    fs_params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_servers.filesystem_server"], env=env)
    async with stdio_client(fs_params) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            await session.call_tool("write_file", {"relative_path": "notes.txt", "content": "mcp nexus phase 3"})
            read_ok = await session.call_tool("read_file", {"relative_path": "notes.txt"})
            assert not read_ok.isError
            traversal = await session.call_tool("read_file", {"relative_path": "../../etc/passwd"})
            assert traversal.isError

    # 3. Analytics, Monitoring, GitHub & REST API custom servers
    for mod, tool_name, args in [
        ("mcp_servers.analytics_server", "detect_anomalies", {"csv_text": "val\n10\n11\n10\n99\n", "column": "val", "z_threshold": 1.4}),
        ("mcp_servers.monitoring_server", "get_app_health", {}),
        ("mcp_servers.github_server", "get_repository_info", {"repository": "nexus-platform/gateway"}),
        ("mcp_servers.rest_api_server", "list_approved_endpoints", {}),
    ]:
        p = StdioServerParameters(command=sys.executable, args=["-m", mod], env=env)
        async with stdio_client(p) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                out = await session.call_tool(tool_name, args)
                assert not out.isError


async def test_live_discovery_schema_drift_faults_and_execution(client: httpx.AsyncClient) -> None:
    headers = await get_auth_headers(client, "administrator")

    # Register fault simulation server via REST API
    create_resp = await client.post(
        "/servers",
        headers=headers,
        json={
            "name": "Fault Simulator",
            "namespace": "fault-sim",
            "description": "Live STDIO fault simulation MCP server",
            "transport": "stdio",
            "protocolVersion": "2025-11-25",
            "ownerTeam": "QA",
            "tags": ["testing"],
            "stdioConfig": {
                "command": sys.executable,
                "args": ["-m", "mcp_servers.fault_sim_server"],
                "envRefs": {"PYTHONPATH": str(BACKEND_DIR), "NEXUS_SIM_PAGINATE": "1"},
                "cwd": str(BACKEND_DIR),
            },
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    srv_id = create_resp.json()["id"]

    # Connect -> runs real initialize + ping + paginated tools/resources/prompts discovery
    conn_resp = await client.post(f"/servers/{srv_id}/connect", headers=headers)
    assert conn_resp.status_code == 200, conn_resp.text
    conn = conn_resp.json()
    assert conn["status"] == "healthy"
    assert conn["toolCount"] == 6

    tools_resp = await client.get("/tools", headers=headers, params={"serverId": srv_id})
    tools = {t["name"]: t for t in tools_resp.json()}
    assert {"echo", "structured_report", "slow_operation", "controlled_failure", "mutable_schema_tool"} <= set(tools.keys())

    # Execute structured_report (validates outputSchema & structuredContent)
    ok_exec = await client.post(
        "/tools/execute",
        headers=headers,
        json={
            "serverId": srv_id,
            "toolId": tools["structured_report"]["id"],
            "arguments": {"topic": "gateway"},
            "source": "playground",
        },
    )
    assert ok_exec.status_code == 200
    assert ok_exec.json()["execution"]["lifecycleStatus"] == "succeeded", ok_exec.json()
    assert ok_exec.json()["execution"]["sanitizedOutput"]["structuredContent"]["status"] == "verified"

    # Controlled tool_error vs protocol_error
    err_exec = await client.post(
        "/tools/execute",
        headers=headers,
        json={"serverId": srv_id, "toolId": tools["controlled_failure"]["id"], "arguments": {"mode": "tool_error"}},
    )
    assert err_exec.json()["execution"]["lifecycleStatus"] == "failed"

    proto_exec = await client.post(
        "/tools/execute",
        headers=headers,
        json={"serverId": srv_id, "toolId": tools["controlled_failure"]["id"], "arguments": {"mode": "protocol_error"}},
    )
    assert proto_exec.json()["execution"]["lifecycleStatus"] == "failed"
    assert "protocol failure" in proto_exec.json()["execution"]["errorMessage"].lower()

    # Timeout classification via slow_operation
    slow_exec = await client.post(
        "/tools/execute",
        headers=headers,
        json={
            "serverId": srv_id,
            "toolId": tools["slow_operation"]["id"],
            "arguments": {"delay_seconds": 1.5},
            "timeoutMs": 500,
        },
    )
    assert slow_exec.json()["execution"]["lifecycleStatus"] == "timed_out", slow_exec.json()

    # Schema drift detection via environment flag simulation on sync
    # Note: because each STDIO session spawns a fresh child, set NEXUS_SIM_SCHEMA_V2=1 in envRefs and sync!
    await client.patch(
        f"/servers/{srv_id}",
        headers=headers,
        json={
            "stdioConfig": {
                "command": sys.executable,
                "args": ["-m", "mcp_servers.fault_sim_server"],
                "envRefs": {"PYTHONPATH": str(BACKEND_DIR), "NEXUS_SIM_SCHEMA_V2": "1"},
                "cwd": str(BACKEND_DIR),
            }
        },
    )
    sync_resp = await client.post(f"/servers/{srv_id}/sync", headers=headers)
    assert sync_resp.status_code == 200

    tools_after = {t["name"]: t for t in (await client.get("/tools", headers=headers, params={"serverId": srv_id})).json()}
    assert tools_after["mutable_schema_tool"]["schemaDriftDetected"] is True

    sec_resp = await client.get("/security", headers=headers)
    assert any(ev["type"] == "schema_drift_detected" for ev in sec_resp.json()["events"])


async def test_end_to_end_downstream_mcp_gateway_with_external_client(seeded_db: None) -> None:
    """Runs a real Uvicorn FastAPI + /mcp gateway over TCP, registers upstream servers, and connects an external MCP client."""
    port = _free_port()
    app = create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    serve_task = asyncio.create_task(server.serve())

    env = {
        **os.environ,
        "APP_ENV": "development",
        "ENABLE_DEV_AUTH": "true",
        "MCP_ALLOW_LOCAL_HTTP_UPSTREAMS": "true",
        "PYTHONPATH": str(BACKEND_DIR),
    }

    try:
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(300):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started, "Uvicorn server did not become ready in time"

        async with httpx.AsyncClient(base_url=base_url, timeout=20.0) as api_http:
            # 1. Unauthenticated /mcp call is rejected with 401
            unauth = await api_http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
            assert unauth.status_code == 401

            # 2. Authenticate as admin via REST and register + connect a brand-new live upstream MCP server (analytics_server)
            tok_resp = await api_http.post(
                "/api/v1/auth/dev-token",
                json={"email": "admin@mcpnexus.dev", "role": "administrator"},
            )
            assert tok_resp.status_code == 200
            admin_headers = {"Authorization": f"Bearer {tok_resp.json()['accessToken']}"}

            reg = await api_http.post(
                "/api/v1/servers",
                headers=admin_headers,
                json={
                    "name": "Live Data Analytics",
                    "namespace": "live-analytics",
                    "description": "Custom analytics server",
                    "transport": "stdio",
                    "protocolVersion": "2025-11-25",
                    "ownerTeam": "Data",
                    "tags": ["analytics"],
                    "stdioConfig": {
                        "command": sys.executable,
                        "args": ["-m", "mcp_servers.analytics_server"],
                        "envRefs": {"PYTHONPATH": str(BACKEND_DIR)},
                        "cwd": str(BACKEND_DIR),
                    },
                },
            )
            assert reg.status_code == 201, reg.text
            srv_id = reg.json()["id"]

            conn = await api_http.post(f"/api/v1/servers/{srv_id}/connect", headers=admin_headers)
            assert conn.status_code == 200, conn.text
            assert conn.json()["status"] == "healthy"

            # 3. Also connect a Streamable HTTP fault_sim_server upstream!
            sim_port = _free_port()
            sim_proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "mcp_servers.fault_sim_server",
                "--transport",
                "streamable-http",
                "--port",
                str(sim_port),
                cwd=str(BACKEND_DIR),
                env=env,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                sim_reg = await api_http.post(
                    "/api/v1/servers",
                    headers=admin_headers,
                    json={
                        "name": "Live HTTP Sim",
                        "namespace": "http-sim",
                        "description": "Streamable HTTP upstream",
                        "transport": "streamable_http",
                        "protocolVersion": "2025-11-25",
                        "ownerTeam": "QA",
                        "tags": ["http"],
                        "httpConfig": {"endpointUrl": f"http://127.0.0.1:{sim_port}/mcp", "authType": "none", "timeoutMs": 10000},
                    },
                )
                assert sim_reg.status_code == 201, sim_reg.text
                sim_id = sim_reg.json()["id"]
                for _ in range(100):
                    try:
                        with socket.create_connection(("127.0.0.1", sim_port), timeout=0.2):
                            break
                    except OSError:
                        await asyncio.sleep(0.05)
                sim_conn = await api_http.post(f"/api/v1/servers/{sim_id}/connect", headers=admin_headers)
                assert sim_conn.status_code == 200, sim_conn.text
                assert sim_conn.json()["status"] == "healthy"

                # 4. Create a scoped service API client with full gateway read/exec permissions, and also verify limited client is denied resources:read
                cli_resp = await api_http.post(
                    "/api/v1/api-clients",
                    headers=admin_headers,
                    json={
                        "name": "E2E Gateway Client",
                        "roleName": "operator",
                        "scopes": ["servers:read", "tools:read", "tools:execute_read", "resources:read", "prompts:read"],
                    },
                )
                assert cli_resp.status_code == 201
                full_cli = cli_resp.json()

                lim_resp = await api_http.post(
                    "/api/v1/api-clients",
                    headers=admin_headers,
                    json={
                        "name": "Limited Scope Client",
                        "roleName": "viewer",
                        "scopes": ["servers:read", "tools:read"],
                    },
                )
                assert lim_resp.status_code == 201
                lim_cli = lim_resp.json()

                # Limited client without resources:read scope is rejected on list_resources
                limited_headers = {"X-Client-ID": lim_cli["clientId"], "X-Client-Secret": lim_cli["rawSecretOnce"]}
                async with httpx.AsyncClient(headers=limited_headers, timeout=20.0) as lim_http:
                    async with streamable_http_client(f"{base_url}/mcp", http_client=lim_http) as (r, w, _):
                        async with ClientSession(r, w) as lim_session:
                            await lim_session.initialize()
                            with pytest.raises(McpError):
                                await lim_session.list_resources()

                # Full-scope external MCP client connects to /mcp via official Streamable HTTP SDK
                ext_headers = {"X-Client-ID": full_cli["clientId"], "X-Client-Secret": full_cli["rawSecretOnce"]}
                async with httpx.AsyncClient(headers=ext_headers, timeout=20.0) as http_cli:
                    async with streamable_http_client(f"{base_url}/mcp", http_client=http_cli) as (r, w, _):
                        async with ClientSession(r, w) as session:
                            init = await session.initialize()
                            assert init.protocolVersion in {"2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"}

                            # Paginate all gateway tools
                            discovered_names: set[str] = set()
                            cursor: str | None = None
                            while True:
                                page = await session.list_tools(cursor=cursor)
                                for t in page.tools:
                                    discovered_names.add(t.name)
                                if not page.nextCursor:
                                    break
                                cursor = page.nextCursor

                            assert "live-analytics.profile_csv" in discovered_names
                            assert "http-sim.echo" in discovered_names

                            # Call tools across both STDIO and Streamable HTTP upstreams through the gateway
                            csv_res = await session.call_tool(
                                "live-analytics.profile_csv",
                                {"csv_text": "colA,colB\n1,a\n2,b\n"},
                            )
                            assert not csv_res.isError
                            assert csv_res.structuredContent["rowCount"] == 2  # type: ignore[index]

                            echo_res = await session.call_tool("http-sim.echo", {"message": "via-gateway"})
                            assert not echo_res.isError
                            assert "via-gateway" in echo_res.content[0].text  # type: ignore[union-attr]

                            # Discover & read namespaced resource + prompt through gateway
                            res_list = await session.list_resources()
                            sim_res = [x for x in res_list.resources if str(x.uri).startswith("nexus://http-sim/")]
                            assert len(sim_res) >= 1
                            read_out = await session.read_resource(sim_res[0].uri)
                            assert isinstance(read_out.contents[0], types.TextResourceContents)
                            assert "ready" in read_out.contents[0].text

                            prm_list = await session.list_prompts()
                            assert any(p.name == "http-sim.fault_test_prompt" for p in prm_list.prompts)
                            prm_out = await session.get_prompt("http-sim.fault_test_prompt", {"target": "e2e"})
                            assert "e2e" in prm_out.messages[0].content.text  # type: ignore[union-attr]

                # 5. Verify executions were recorded in dashboard execution history
                execs = await api_http.get("/api/v1/executions", headers=admin_headers)
                assert execs.status_code == 200
                tool_names = [e["toolName"] for e in execs.json()["items"]]
                assert "profile_csv" in tool_names
                assert "echo" in tool_names
            finally:
                sim_proc.terminate()
                await asyncio.wait_for(sim_proc.wait(), timeout=5.0)
    finally:
        server.should_exit = True
        await serve_task
