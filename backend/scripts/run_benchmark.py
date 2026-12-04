"""Controlled local performance benchmark measuring actual latency, throughput, and cache deltas.

Usage:
  cd backend && .venv/bin/python scripts/run_benchmark.py
"""

import asyncio
import json
import os
import platform
import sys
import time
import uuid
from typing import Any

import httpx

from app.core.config import get_settings
from app.db.base import find_one, insert_doc
from app.db.seed import seed_database
from app.db.session import close_mongo_clients, open_db_session
from app.main import create_app
from app.mcp.discovery import discover_and_sync_server
from app.mcp.transports import open_mcp_session
from app.models.identity import Organization, Workspace
from app.models.mcp import McpServer, ServerCapability, ServerConnectionMetadata
from app.rag.indexer import tool_indexer
from app.rag.store import pinecone_store


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, int(pct * (len(ordered) - 1)))
    return round(ordered[idx], 2)


async def _measure_concurrent_workload(
    ac: httpx.AsyncClient,
    headers: dict[str, str],
    server_id: str,
    tool_id: str,
    *,
    concurrency: int = 8,
    total_requests: int = 40,
) -> dict[str, Any]:
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    errors = 0

    async def _one(i: int) -> None:
        nonlocal errors
        async with sem:
            t0 = time.perf_counter()
            if i % 3 == 0:
                r = await ac.get(
                    "/api/v1/tools/semantic-search",
                    params={"query": "postgres sql schema", "mode": "hybrid"},
                    headers=headers,
                )
            elif i % 3 == 1:
                r = await ac.post(
                    "/api/v1/tools/execute",
                    json={"serverId": server_id, "toolId": tool_id, "arguments": {"sql": "SELECT 1;", "limit": 5}, "source": "playground"},
                    headers=headers,
                )
            else:
                r = await ac.get("/api/v1/analytics", headers=headers)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            if r.status_code >= 400:
                errors += 1

    t_start = time.perf_counter()
    await asyncio.gather(*[_one(i) for i in range(total_requests)])
    wall_s = max(0.001, time.perf_counter() - t_start)

    return {
        "totalRequests": total_requests,
        "concurrency": concurrency,
        "wallTimeSec": round(wall_s, 3),
        "throughputReqPerSec": round(total_requests / wall_s, 2),
        "errorCount": errors,
        "errorRatePercent": round((errors / max(1, total_requests)) * 100.0, 2),
        "p50LatencyMs": _percentile(latencies_ms, 0.50),
        "p95LatencyMs": _percentile(latencies_ms, 0.95),
        "p99LatencyMs": _percentile(latencies_ms, 0.99),
    }


async def _run_benchmarks() -> dict[str, Any]:
    app = create_app()
    try:
        async with open_db_session() as db:
            await seed_database(db)
            ws = await find_one(db, Workspace)
            assert ws is not None
            pg_srv = McpServer(
                workspace_id=ws.id,
                name="Benchmark Live PostgreSQL",
                namespace="bench-pg",
                description="Benchmark PostgreSQL STDIO MCP server",
                transport="stdio",
                status="healthy",
                enabled=True,
                protocol_version="2025-11-25",
                supports_lifecycle_init=True,
                trust_level="verified",
                owner_team="Platform",
                tags=["bench"],
                stdio_config={"command": sys.executable, "args": ["-m", "mcp_servers.postgres_server", "--transport", "stdio"]},
            )
            await insert_doc(db, pg_srv)
            await insert_doc(
                db,
                ServerConnectionMetadata(server_id=pg_srv.id, latency_ms=20, uptime_percent=100.0, connection_phase="healthy"),
            )
            await insert_doc(db, ServerCapability(server_id=pg_srv.id))
            await discover_and_sync_server(db, pg_srv)

            # Compare uncached vs cached Pinecone vector discovery indexing
            t0 = time.perf_counter()
            uncached_res = await tool_indexer.sync_workspace(db, ws.id)
            uncached_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            t1 = time.perf_counter()
            cached_res = await tool_indexer.sync_workspace(db, ws.id)
            cached_ms = round((time.perf_counter() - t1) * 1000.0, 2)
            _ = await find_one(db, Organization)

        # Compare direct STDIO MCP call vs gateway-mediated REST execution
        stdio_cfg = {"command": sys.executable, "args": ["-m", "mcp_servers.postgres_server", "--transport", "stdio"]}
        t_direct0 = time.perf_counter()
        async with open_mcp_session(transport="stdio", stdio_config=stdio_cfg, timeout_seconds=15.0) as opened:
            await opened.session.list_tools()
            await opened.session.call_tool("inspect_schema", {})
        direct_mcp_ms = round((time.perf_counter() - t_direct0) * 1000.0, 2)

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            tok = (
                await ac.post("/api/v1/auth/dev-token", json={"email": "admin@mcpnexus.dev", "role": "administrator"})
            ).json()["accessToken"]
            headers = {"Authorization": f"Bearer {tok}"}
            tools = (await ac.get("/api/v1/tools", headers=headers)).json()
            pg_tool = next(t for t in tools if t["name"] == "query_readonly")

            t_gw0 = time.perf_counter()
            gw_exec = await ac.post(
                "/api/v1/tools/execute",
                json={
                    "serverId": pg_tool["serverId"],
                    "toolId": pg_tool["id"],
                    "arguments": {"sql": "SELECT 1;", "limit": 5},
                    "source": "playground",
                },
                headers=headers,
            )
            gateway_exec_ms = round((time.perf_counter() - t_gw0) * 1000.0, 2)
            assert gw_exec.status_code == 200

            concurrent = await _measure_concurrent_workload(
                ac, headers, pg_tool["serverId"], pg_tool["id"], concurrency=10, total_requests=45
            )
            metrics_text = (await ac.get("/metrics")).text

        return {
            "hardwareAndEnv": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "cpuCount": os.cpu_count(),
                "transportMode": "ASGI in-process + local STDIO MCP SDK + in-memory Pinecone + in-memory MongoDB",
            },
            "discoveryComparison": {
                "uncachedIndexMs": uncached_ms,
                "uncachedStats": uncached_res,
                "cachedIncrementalMs": cached_ms,
                "cachedStats": cached_res,
            },
            "directVsGatewayMs": {
                "directStdioConnectListCallMs": direct_mcp_ms,
                "gatewayPolicyValidatedExecMs": gateway_exec_ms,
            },
            "concurrentWorkload": concurrent,
            "prometheusScrapedBytes": len(metrics_text.encode("utf-8")),
        }
    finally:
        await close_mongo_clients()


def main() -> dict[str, Any]:
    db_name = f"bench_{uuid.uuid4().hex[:8]}"
    os.environ["MONGODB_URI"] = f"memory://localhost/{db_name}"
    os.environ["MONGODB_DB_NAME"] = db_name
    os.environ["ENABLE_DEV_AUTH"] = "true"
    os.environ["PINECONE_IN_MEMORY"] = "true"
    os.environ["RATE_LIMIT_REQUESTS_PER_MINUTE"] = "5000"
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()

    return asyncio.run(_run_benchmarks())


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
