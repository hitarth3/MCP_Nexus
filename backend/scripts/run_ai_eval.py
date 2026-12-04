import asyncio
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.db.base import find_one, insert_doc
from app.db.seed import seed_database
from app.db.session import close_mongo_clients, open_db_session
from app.mcp.discovery import discover_and_sync_server
from app.models.governance import Policy
from app.models.identity import Organization, User, Workspace
from app.models.mcp import McpServer, ServerCapability, ServerConnectionMetadata
from app.rag.evaluator import run_ai_evaluation
from app.rag.store import pinecone_store

BACKEND_DIR = Path(__file__).resolve().parents[1]


async def _register_live_eval_servers(db: Any, workspace_id: Any) -> None:
    await insert_doc(
        db,
        Policy(
            workspace_id=workspace_id,
            name="Require Approval for Mutations",
            description="Require approval for write/destructive actions",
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
    sandbox_dir = str(Path(tempfile.gettempdir()) / "mcp_nexus_eval_fs")
    os.makedirs(sandbox_dir, exist_ok=True)
    specs = [
        ("Live PostgreSQL MCP", "pg-live", "mcp_servers.postgres_server", {"PYTHONPATH": str(BACKEND_DIR)}),
        ("Live GitHub MCP", "gh-live", "mcp_servers.github_server", {"PYTHONPATH": str(BACKEND_DIR)}),
        ("Live Monitoring MCP", "obs-live", "mcp_servers.monitoring_server", {"PYTHONPATH": str(BACKEND_DIR)}),
        (
            "Live Filesystem MCP",
            "fs-live",
            "mcp_servers.filesystem_server",
            {"PYTHONPATH": str(BACKEND_DIR), "NEXUS_FS_ROOT": sandbox_dir},
        ),
    ]
    for name, ns, mod, env_refs in specs:
        srv = McpServer(
            workspace_id=workspace_id,
            name=name,
            namespace=ns,
            description=f"Live {name}",
            transport="stdio",
            status="healthy",
            enabled=True,
            protocol_version="2025-11-25",
            supports_lifecycle_init=True,
            trust_level="verified",
            owner_team="Platform Engineering",
            tags=["live", ns],
            stdio_config={"command": sys.executable, "args": ["-m", mod], "envRefs": env_refs, "cwd": str(BACKEND_DIR)},
        )
        await insert_doc(db, srv)
        await insert_doc(
            db,
            ServerConnectionMetadata(server_id=srv.id, latency_ms=20, uptime_percent=100.0, connection_phase="healthy"),
        )
        await insert_doc(db, ServerCapability(server_id=srv.id))
        await discover_and_sync_server(db, srv)


async def _run_eval_db() -> dict[str, Any]:
    try:
        async with open_db_session() as db:
            await seed_database(db)
            ws = await find_one(db, Workspace)
            org = await find_one(db, Organization)
            user = await find_one(db, User)
            assert ws is not None and org is not None and user is not None

            await _register_live_eval_servers(db, ws.id)

            return await run_ai_evaluation(
                db,
                workspace_id=str(ws.id),
                organization_id=str(org.id),
                user_id=str(user.id),
            )
    finally:
        await close_mongo_clients()


def main() -> dict[str, Any]:
    db_name = f"ai_eval_{uuid.uuid4().hex[:8]}"
    os.environ["MONGODB_URI"] = f"memory://localhost/{db_name}"
    os.environ["MONGODB_DB_NAME"] = db_name
    os.environ["PINECONE_IN_MEMORY"] = "true"
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()

    return asyncio.run(_run_eval_db())


if __name__ == "__main__":
    result = main()
    print(json.dumps(result, indent=2))
