# MCP Nexus — Intelligent MCP Infrastructure & Governance Platform

Enterprise-grade control plane for registering, discovering, governing, monitoring, testing, and orchestrating upstream **Model Context Protocol (MCP)** servers alongside a downstream `/mcp` Streamable HTTP Gateway, Hybrid Pinecone RAG Tool Discovery, LangGraph Multi-Agent Orchestration, and Cross-Server DAG Workflows.

---

## Problem Statement & Solution

Organizations adopting MCP face fragmented server configs, unchecked tool permissions, exposed credentials, blind execution pipelines, and tool overload when scaling to dozens of servers.

**MCP Nexus** solves this by placing a deterministic governance control plane and universal `/mcp` gateway between users/agents/external MCP hosts and upstream MCP tools:

- **Control Plane UI:** React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui, React Flow, Monaco Editor, Recharts, TanStack Query, Zustand.
- **Management Backend:** Python 3.12, FastAPI, async MongoDB (`pymongo.AsyncMongoClient`), Redis, Celery Worker & Beat.
- **Protocol & Gateway:** Official Python MCP SDK (`mcp==1.30.0`), upstream STDIO / Streamable HTTP / legacy SSE transports, downstream Streamable HTTP `/mcp` server with namespace mapping (`SEP-986`), circuit breakers, and health-aware replica routing.
- **Security Firewall & Hardening:** Default-deny pre-dispatch `MCPFirewall`, `threat_detector` (tool poisoning, indirect prompt injection, path traversal, SSRF, DNS rebinding checks, secret leak redaction), Fernet credential encryption, sliding-window rate limiting, strict CSP headers, and immutable audit trails.
- **AI & RAG Layer:** Pinecone vector store + Sentence Transformers (`all-MiniLM-L6-v2` + deterministic offline fallback), 7-node LangGraph `StateGraph` with durable MongoDB Human-in-the-Loop (`AgentCheckpoint`), OpenAI-compatible & Ollama model support, and safe AST-evaluated cross-server DAG workflows.
- **Observability:** OpenTelemetry spans, `/metrics` Prometheus exporter, Grafana dashboards, alert rules, and MongoDB-aggregated analytics.

---

## Quick Start

### Option A: Local Development (`./start.sh` or manual)

```bash
# 1. Start frontend + backend with MongoDB configuration from backend/.env
./start.sh
```

Manual startup:

```bash
# Frontend (http://localhost:5173)
cp .env.example .env
npm install
npm run dev

# Backend (http://127.0.0.1:8000)
cd backend
cp .env.example .env
uv sync
uv run python -m app.db.init_db
uv run uvicorn app.main:app --reload --port 8000
```

### Option B: Docker Compose Stack (With Profiles)

```bash
# Core stack (Redis, Qdrant, FastAPI, Worker, Beat; add --profile local-db for local MongoDB)
docker compose up -d

# Full stack including Keycloak, Nginx Reverse Proxy, Frontend, Monitoring, & Isolated MCP Servers
docker compose --profile full up -d

# Monitoring only (OTel Collector, Prometheus :9090, Grafana :3001)
docker compose --profile monitoring up -d
```

---

## Core Workflows & Usage

1. **Register Upstream MCP Servers:** Navigate to **MCP Servers -> Add MCP Server** (`stdio` or `streamable_http`), attach encrypted `vault://...` credential references, test reachability, and synchronize tools/resources/prompts.
2. **External MCP Hosts via `/mcp` Gateway:** Connect any standard MCP client (`MCP Inspector` or Python SDK `streamable_http_client`) to `http://<host>:8000/mcp` with a Bearer JWT or `X-Client-ID`/`X-Client-Secret` API client credential. All catalog discovery (`tools/list`, `resources/list`, `prompts/list`) and invocations route through the policy firewall automatically.
3. **Manual Playground & AI Assistant:** Run tools manually in **MCP Playground**, browse semantically in **Tool Explorer -> RAG Hybrid Search**, or execute cross-server natural-language tasks in **AI Assistant** (pausing mutating operations at **Approvals**).
4. **Visual Workflows:** Build, DAG-validate, and run multi-server pipelines in **Workflow Builder** (including prebuilt *Data Quality Investigation*, *GitHub Issue Investigation*, and *System Health Monitoring* templates).

---

## Testing, Benchmarks & Documentation

```bash
# Frontend typecheck, lint, tests, and production build
npm run typecheck && npm run lint && npm run test && npm run build

# Backend lint, strict mypy, and full integration/security/MCP suite
cd backend
.venv/bin/ruff check app mcp_servers scripts tests
.venv/bin/mypy app mcp_servers
.venv/bin/pytest -v

# Reproducible AI/RAG benchmark, performance benchmark, and end-to-end demo
.venv/bin/python scripts/run_ai_eval.py
.venv/bin/python scripts/run_benchmark.py
.venv/bin/python scripts/final_demo.py
```

### Technical Documentation
- [Architecture Overview](docs/architecture.md)
- [MCP Protocol & Gateway Design](docs/mcp-protocol.md)
- [API Reference](docs/api-reference.md)
- [Security & Threat Protection](docs/security.md)
- [Database Schema & Migrations](docs/database.md)
- [Production Deployment & Operations](docs/deployment.md)
- [AI Evaluation & Performance Benchmarks](docs/evaluation.md)
