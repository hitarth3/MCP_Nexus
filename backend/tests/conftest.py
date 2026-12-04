import os
import sys
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import httpx
import pytest

from app.core.config import get_settings
from app.core.security import hash_api_secret
from app.db.base import find_one, insert_doc
from app.db.indexes import ensure_indexes
from app.db.seed import SEED_WS_ID, seed_database
from app.db.session import MongoDatabase, get_database, reset_mongo_clients
from app.main import create_app
from app.mcp.discovery import discover_and_sync_server
from app.models.governance import Policy
from app.models.identity import ApiClient
from app.models.mcp import McpServer, ServerCapability, ServerConnectionMetadata
from app.rag.store import pinecone_store

BACKEND_DIR = Path(__file__).resolve().parents[1]


async def setup_live_test_mcp_workspace(db: MongoDatabase) -> None:
    """Registers real local STDIO MCP servers + test policies/API client cleanly for test suites."""
    existing_pg = await find_one(
        db, McpServer, {"workspace_id": SEED_WS_ID, "namespace": "pg-live"}
    )
    if existing_pg is not None:
        return

    # Test API Client (isolated to tests)
    await insert_doc(
        db,
        ApiClient(
            workspace_id=SEED_WS_ID,
            name="Test Pipeline Runner",
            client_id="nx_cli_test_runner",
            secret_hash=hash_api_secret("nx_sec_test_runner"),
            scopes=["servers:read", "tools:read"],
            role_name="viewer",
            status="active",
        ),
    )

    # Test policies: viewer cannot mutate; all write/destructive operations require approval
    await insert_doc(
        db,
        Policy(
            workspace_id=SEED_WS_ID,
            name="Block Viewer Mutations",
            description="Viewers may never run write or destructive tools",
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
            description="All write and destructive tools require human approval",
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

    sandbox_dir = str(BACKEND_DIR / ".pytest_cache" / "fs_sandbox")
    os.makedirs(sandbox_dir, exist_ok=True)
    live_specs = [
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
    for name, ns, mod, env_refs in live_specs:
        srv = McpServer(
            workspace_id=SEED_WS_ID,
            name=name,
            namespace=ns,
            description=f"Test live {name}",
            transport="stdio",
            status="healthy",
            enabled=True,
            protocol_version="2025-11-25",
            supports_lifecycle_init=True,
            trust_level="verified",
            owner_team="Platform Engineering",
            tags=["live", ns],
            stdio_config={"command": sys.executable, "args": ["-m", mod], "envRefs": env_refs, "cwd": str(BACKEND_DIR)},
            is_mock_adapter=False,
        )
        await insert_doc(db, srv)
        await insert_doc(
            db,
            ServerConnectionMetadata(
                server_id=srv.id, latency_ms=25, uptime_percent=100.0, connection_phase="healthy"
            ),
        )
        await insert_doc(db, ServerCapability(server_id=srv.id))
        await discover_and_sync_server(db, srv)


@pytest.fixture(scope="session")
def test_db_name() -> str:
    return f"mcp_nexus_test_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="session", autouse=True)
def configured_test_env(test_db_name: str) -> None:
    os.environ["APP_ENV"] = "development"
    os.environ["ENABLE_DEV_AUTH"] = "true"
    os.environ["PINECONE_IN_MEMORY"] = "true"
    os.environ["MONGODB_URI"] = f"memory://localhost/{test_db_name}"
    os.environ["MONGODB_DB_NAME"] = test_db_name
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()


@pytest.fixture(scope="session")
async def seeded_db(configured_test_env: None) -> AsyncGenerator[None, None]:
    db = get_database()
    await ensure_indexes(db)
    await seed_database(db)
    await setup_live_test_mcp_workspace(db)
    yield
    await reset_mongo_clients()


@pytest.fixture
async def db_session(seeded_db: None) -> AsyncGenerator[MongoDatabase, None]:
    yield get_database()


@pytest.fixture
async def client(seeded_db: None) -> AsyncGenerator[httpx.AsyncClient, None]:
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver/api/v1") as ac:
        yield ac


async def get_auth_headers(
    client: httpx.AsyncClient, role: str = "administrator", email: str | None = None
) -> dict[str, str]:
    target_email = email or {
        "administrator": "admin@mcpnexus.dev",
        "developer": "developer@mcpnexus.dev",
        "operator": "operator@mcpnexus.dev",
        "viewer": "viewer@mcpnexus.dev",
    }[role]
    resp = await client.post("/auth/dev-token", json={"email": target_email, "role": role})
    assert resp.status_code == 200, resp.text
    token = resp.json()["accessToken"]
    return {"Authorization": f"Bearer {token}"}
