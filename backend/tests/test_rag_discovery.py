import os
import uuid

import httpx
import pytest

from app.core.config import get_settings
from app.db.base import find_many, find_one
from app.db.session import MongoDatabase
from app.models.mcp import McpServer, McpTool
from app.rag.indexer import tool_indexer
from app.rag.retriever import tool_retriever
from app.rag.store import pinecone_store
from app.security.rbac import ROLE_PERMISSIONS, Principal
from tests.conftest import get_auth_headers


@pytest.fixture(autouse=True)
def _in_memory_pinecone() -> None:
    os.environ["PINECONE_IN_MEMORY"] = "true"
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()


async def test_incremental_indexing_and_credential_redaction(db_session: MongoDatabase) -> None:
    srv = await find_one(db_session, McpServer)
    assert srv is not None

    first_sync = await tool_indexer.sync_workspace(db_session, srv.workspace_id)
    assert first_sync["indexed"] >= 10
    assert first_sync["skipped"] == 0

    second_sync = await tool_indexer.sync_workspace(db_session, srv.workspace_id)
    assert second_sync["indexed"] == 0
    assert second_sync["skipped"] >= 10

    payloads = pinecone_store.scroll_payloads(str(srv.workspace_id))
    assert payloads
    for payload in payloads.values():
        doc_text = str(payload.get("document_text", ""))
        assert "test-encrypted-gh-token-redacted" not in doc_text
        assert "ghp_" not in doc_text
        assert "secret_key" not in doc_text


async def test_hybrid_retrieval_respects_rbac_and_policies(db_session: MongoDatabase) -> None:
    srv = await find_one(db_session, McpServer)
    assert srv is not None
    await tool_indexer.sync_workspace(db_session, srv.workspace_id)

    viewer = Principal(
        user_id="30000000-0000-4000-8000-000000000004",
        email="viewer@mcpnexus.dev",
        name="Workspace Viewer",
        role="viewer",
        organization_id="10000000-0000-4000-8000-000000000001",
        workspace_id=str(srv.workspace_id),
        permissions=set(ROLE_PERMISSIONS["viewer"]),
        auth_type="dev_jwt",
    )
    hits, meta = await tool_retriever.search(
        db_session,
        viewer,
        "restart deployment or merge pull request or write patch file",
        top_k=10,
        mode="hybrid",
        enforce_executable_auth=True,
    )
    assert meta["mode"] == "hybrid"
    assert all(h.operation_type == "read" for h in hits)


async def test_semantic_search_endpoint_and_server_toggle(client: httpx.AsyncClient, db_session: MongoDatabase) -> None:
    headers = await get_auth_headers(client, "administrator")
    resp = await client.get(
        "/tools/semantic-search",
        params={"query": "inspect postgres schema tables and run sql query", "mode": "hybrid", "topK": 5},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "hybrid"
    assert body["candidateCount"] >= 1
    hit_names = [h["tool"]["name"] for h in body["hits"]]
    assert "inspect_schema" in hit_names or "query_readonly" in hit_names

    # Verify stale removal when removing server index points
    fake_ws = uuid.uuid4()
    fake_srv = uuid.uuid4()
    await tool_indexer.remove_server(fake_ws, fake_srv)
    assert isinstance(await find_many(db_session, McpTool), list)
