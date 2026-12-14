# MCP Nexus Backend (Phase 4 — Intelligent RAG, Multi-Agent & Workflow Engine)

Modular FastAPI, MongoDB, Redis, Pinecone, Celery, WebSockets, Keycloak OIDC, **Model Context Protocol (MCP)** host & `/mcp` gateway, **Hybrid Pinecone RAG Tool Discovery**, **LangGraph 7-Agent Orchestration with HITL Checkpoints**, and **Cross-Server DAG Workflow Engine**.

---

## MCP SDK & Protocol Compatibility

- **Official SDK:** `mcp==1.30.0` (`modelcontextprotocol/python-sdk`)
- **Supported Protocol Revisions:** `2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25` (`LATEST_PROTOCOL_VERSION = "2025-11-25"`)
- **Upstream Transports:** `stdio` (`StdioServerParameters`), `streamable_http` (`streamable_http_client`), and optional legacy `sse` compatibility (`sse_client`)
- **Downstream Gateway:** `StreamableHTTPSessionManager` mounted directly at `/mcp` (`AuthenticatedGatewayASGI`) enforcing Bearer JWT or `X-Client-ID`/`X-Client-Secret` authentication, workspace isolation, RBAC, PolicyEngine, ApprovalService, JSON Schema validation, and audit logging.

> **Architecture Boundary:** Every AI agent action and workflow MCP tool step executes strictly through `ExecutionLifecycleService` and `PolicyEngine`. Model provider credentials are Fernet-encrypted at rest and never exposed back to the browser. When no LLM provider is configured, deterministic planning + Qdrant RAG + manual MCP execution remain fully operational.

---

## Phase 4 AI, RAG & Workflow Subsystems

- **Hybrid RAG Discovery (`app/rag/`):** Indexes discovered MCP tools, schemas, resources, and prompts into Pinecone (`sentence-transformers/all-MiniLM-L6-v2` with automatic offline deterministic 384-d projection fallback), combining Pinecone cosine similarity + BM25 lexical scoring + RBAC/`PolicyEngine` filtering via `/api/v1/tools/semantic-search`.
- **LangGraph Multi-Agent Orchestrator (`app/agents/`):** Compiled 7-node `StateGraph` (`supervisor`, `planner`, `discovery`, `schema_validator`, `executor`, `recovery`, `evaluator`) backed by MongoDB checkpoints (`agent_checkpoints`) for durable human-in-the-loop approval suspend & resume.
- **DAG Workflow Engine (`app/workflows/`):** Topological cycle validation, upstream `{{steps.<id>.*}}` variable validation, safe AST-only condition & transform evaluator (zero `eval`/`exec`), bounded parallel wave execution, safe read-only retries, cancellation, and three cross-server workflow templates.
- **AI Evaluation Suite (`scripts/run_ai_eval.py`):** Reproducible benchmark measuring Recall@1/3/5, MRR (`keyword` vs `semantic` vs `hybrid`), tool selection accuracy, JSON schema validation rate, policy violation rate, and adversarial resilience:

```bash
cd backend
.venv/bin/python scripts/run_ai_eval.py
```

---

## Custom MCP Servers (`backend/mcp_servers/`)

Every custom server is built using the official Python MCP SDK and runs standalone via STDIO or Streamable HTTP:

```bash
cd backend
uv run python -m mcp_servers.postgres_server --transport stdio
uv run python -m mcp_servers.github_server --transport stdio
uv run python -m mcp_servers.filesystem_server --transport stdio
uv run python -m mcp_servers.rest_api_server --transport stdio
uv run python -m mcp_servers.monitoring_server --transport stdio
uv run python -m mcp_servers.analytics_server --transport stdio
uv run python -m mcp_servers.fault_sim_server --transport streamable-http --port 8107
```

---

## Standalone Gateway Demo Client

```bash
cd backend
# With FastAPI running on http://127.0.0.1:8000
uv run python scripts/gateway_demo.py
```

---

## Verification

```bash
cd backend
uv run ruff check app mcp_servers tests
uv run mypy app mcp_servers
uv run pytest -v
```
