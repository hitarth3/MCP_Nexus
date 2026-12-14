# API Reference

All management endpoints are versioned under `/api/v1` and documented interactively at `/api/v1/openapi.json` and `/api/v1/docs`. Root infrastructure endpoints expose `/api/v1/health`, `/api/v1/ready`, `/metrics` (Prometheus), and `/mcp` (Downstream MCP Streamable HTTP).

## Authentication & Workspaces
- `POST /api/v1/auth/dev-token` — Issue development JWT (blocked when `APP_ENV=production`).
- `GET /api/v1/auth/me` — Current authenticated principal profile and permissions.

## MCP Servers & Registry
- `GET /api/v1/servers` / `POST /api/v1/servers` — List and register workspace MCP servers (`stdio` / `streamable_http`).
- `GET /api/v1/servers/{id}` / `PUT /api/v1/servers/{id}` / `DELETE /api/v1/servers/{id}` — Server details, updates, deletion.
- `POST /api/v1/servers/{id}/connect`, `/disconnect`, `/reconnect`, `/test`, `/sync`, `/toggle-disable` — Connection & live MCP discovery synchronization.
- `GET /api/v1/registry` — Curated server templates.

## Catalog, Semantic RAG & Playground
- `GET /api/v1/tools` — Keyword/filter catalog across discovered workspace tools.
- `GET /api/v1/tools/semantic-search` — Hybrid Pinecone + BM25 search (`mode=hybrid|semantic|keyword`, RBAC/policy filtered).
- `POST /api/v1/tools/execute` — Synchronous/asynchronous governed execution returning `Execution`, `approvalCreated`, and `blocked`.
- `GET /api/v1/resources`, `POST /api/v1/resources/{id}/read`, `GET /api/v1/prompts`, `POST /api/v1/prompts/{id}/render`.
- `GET /api/v1/inspector/messages`, `POST /api/v1/inspector/send` — Live JSON-RPC protocol inspector (diagnostic mode gated).

## AI Orchestration & Workflows
- `GET /api/v1/workflows`, `POST /api/v1/workflows`, `POST /api/v1/workflows/validate`, `GET /api/v1/workflows/examples`
- `POST /api/v1/workflows/{id}/run`, `POST /api/v1/workflows/runs/{run_id}/cancel`
- `GET /api/v1/assistant/conversations`, `POST /api/v1/assistant/message`, `GET /api/v1/assistant/runs`

## Governance, Telemetry & Settings
- `GET /api/v1/executions`, `GET /api/v1/executions/{id}`, `POST /api/v1/executions/{id}/cancel`
- `GET /api/v1/approvals`, `POST /api/v1/approvals/{id}/approve`, `POST /api/v1/approvals/{id}/reject`
- `GET /api/v1/security`, `POST /api/v1/security/policies`, `POST /api/v1/security/policies/{id}/toggle`, `POST /api/v1/security/simulate`
- `GET /api/v1/analytics` — Live aggregated MongoDB throughput, p50/p95/p99 latency, error rate, and token usage.
- `GET /api/v1/audit-logs` — Immutable workspace audit history.
- `GET/POST/DELETE /api/v1/settings/model-providers` — Encrypted OpenAI-compatible & Ollama configuration (never returns raw API keys).
- `WS /api/v1/ws?token=...` — Authenticated workspace event stream.
