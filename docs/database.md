# Database Schema & Collections (MongoDB)

MongoDB (via native async `pymongo.AsyncMongoClient` and Pydantic v2 document models in `backend/app/models/`, with idempotent indexes in `backend/app/db/indexes.py`) serves as the durable source of truth across workspaces, MCP capabilities, executions, approvals, workflows, and LangGraph HITL checkpoints.

## Core Design Principles
- **UUID Primary Keys (`_id`) & UTC Timestamps:** Every document uses stringified UUID `_id` primary keys and timezone-aware UTC `datetime` BSON fields (`tz_aware=True`).
- **Workspace Isolation:** Workspace-scoped `workspace_id` fields and compound indexes enforce strict multi-tenant filtering in repositories, firewall, RAG vector indexes, and WebSockets.
- **Historical Execution Snapshots:** `executions` captures immutable snapshots (`server_name_snapshot`, `tool_name_snapshot`) so audit trails survive server edits or deletion.

## Collection Relationships

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ WORKSPACES : contains
    WORKSPACES ||--o{ MEMBERSHIPS : has
    USERS ||--o{ MEMBERSHIPS : belongs_to
    ROLES ||--o{ MEMBERSHIPS : assigns

    WORKSPACES ||--o{ MCP_SERVERS : registers
    MCP_SERVERS ||--o{ SERVER_CREDENTIALS : uses
    MCP_SERVERS ||--o{ TOOLS : exposes
    TOOLS ||--o{ TOOL_SCHEMA_VERSIONS : versions
    MCP_SERVERS ||--o{ RESOURCES : provides
    MCP_SERVERS ||--o{ PROMPTS : provides

    WORKSPACES ||--o{ EXECUTIONS : tracks
    EXECUTIONS ||--o{ EXECUTION_EVENTS : logs
    EXECUTIONS ||--o| APPROVALS : gated_by
    WORKSPACES ||--o{ POLICIES : enforces
    WORKSPACES ||--o{ SECURITY_EVENTS : records
    WORKSPACES ||--o{ AUDIT_LOGS : records

    WORKSPACES ||--o{ WORKFLOWS : owns
    WORKFLOWS ||--o{ WORKFLOW_RUNS : executes
    WORKFLOW_RUNS ||--o{ WORKFLOW_STEP_RUNS : tracks

    WORKSPACES ||--o{ CONVERSATIONS : holds
    CONVERSATIONS ||--o{ AGENT_RUNS : orchestrates
    AGENT_RUNS ||--o{ AGENT_CHECKPOINTS : checkpoints
    WORKSPACES ||--o{ MODEL_PROVIDER_CONFIGS : stores
```

## Index Management
Indexes and unique constraints (including partial unique indexes for optional `idempotency_key` on `executions`) are declared in `backend/app/db/indexes.py` and ensured idempotently on FastAPI startup and via `python -m app.db.init_db`.
