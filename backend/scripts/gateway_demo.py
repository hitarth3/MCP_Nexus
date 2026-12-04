"""Standalone Python MCP client demonstrating external interoperability with the MCP Nexus /mcp gateway.

Usage:
  1. Start the MCP Nexus backend on http://127.0.0.1:8000
  2. Create a Service API Client in Settings -> API Clients (or POST /api/v1/api-clients)
  3. Export NEXUS_CLIENT_ID and NEXUS_CLIENT_SECRET, then run: python scripts/gateway_demo.py
"""

import asyncio
import os
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main() -> None:
    base_url = os.getenv("NEXUS_URL", "http://127.0.0.1:8000").rstrip("/")
    client_id = os.getenv("NEXUS_CLIENT_ID")
    client_secret = os.getenv("NEXUS_CLIENT_SECRET")
    if not client_id or not client_secret:
        print("Error: NEXUS_CLIENT_ID and NEXUS_CLIENT_SECRET environment variables are required.", file=sys.stderr)
        sys.exit(2)

    headers = {
        "X-Client-ID": client_id,
        "X-Client-Secret": client_secret,
    }

    async with httpx.AsyncClient(headers=headers, timeout=15.0) as http_client:
        async with streamable_http_client(f"{base_url}/mcp", http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                init_res = await session.initialize()
                print("Gateway protocolVersion:", init_res.protocolVersion)

                tools = await session.list_tools()
                print(f"Discovered {len(tools.tools)} gateway tools:")
                for t in tools.tools:
                    print(f"  - {t.name}: {t.description}")

                resources = await session.list_resources()
                print(f"Discovered {len(resources.resources)} gateway resources:")
                for r in resources.resources:
                    print(f"  - {r.uri} ({r.mimeType})")

                prompts = await session.list_prompts()
                print(f"Discovered {len(prompts.prompts)} gateway prompts:")
                for p in prompts.prompts:
                    print(f"  - {p.name}")


if __name__ == "__main__":
    asyncio.run(main())
