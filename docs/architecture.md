# Architecture Overview

MCP Nexus implements a modular monolith backend paired with an enterprise React SPA, a universal downstream `/mcp` Streamable HTTP gateway, isolated upstream MCP client runners, Pinecone hybrid RAG retrieval, LangGraph multi-agent orchestration, and Prometheus/OpenTelemetry observability.

## System Architecture

```mermaid
flowchart LR
    UI["React Dashboard SPA (:5173 / Nginx :80)"] -->|REST + WebSocket /api/v1| NGINX["Nginx Reverse Proxy"]
    EXT["External MCP Hosts (Claude / Inspector / SDK)"] -->|Streamable HTTP /mcp| NGINX
    NGINX --> API["FastAPI Control Plane & /mcp Gateway (:8000)"]

    subgraph Core Backend
        API --> FW["MCP Security Firewall & Threat Detector"]
        FW --> EXEC["Execution Lifecycle & Router"]
        API --> RAG["Pinecone Hybrid Tool Retriever"]
        API --> LG["LangGraph 7-Agent Orchestrator"]
        API --> DAG["Cross-Server DAG Workflow Engine"]
        LG --> EXEC
        DAG --> EXEC
    end

    EXEC -->|STDIO / Streamable HTTP / SSE| UP["Upstream MCP Servers (Postgres, GitHub, FS, Monitoring, Analytics, REST)"]
    API --> MONGO["MongoDB (State, Audit, Checkpoints, Encrypted Creds)"]
    API --> REDIS["Redis 7 (Pub/Sub & Celery Broker)"]
    RAG --> PINECONE["Pinecone Serverless Index"]
    WORKER["Celery Worker & Beat"] --> MONGO
    WORKER --> PINECONE
    API -->|/metrics + OTLP| PROM["Prometheus & Grafana / OTel Collector"]
```

## Multi-Agent & HITL Execution Flow

```mermaid
sequenceDiagram
    actor User
    participant API as FastAPI + LangGraph
    participant RAG as Pinecone Hybrid Retriever
    participant FW as MCPFirewall + PolicyEngine
    participant DB as MongoDB Checkpoints
    participant MCP as Upstream MCP Server

    User->>API: Submit natural-language task
    API->>RAG: Semantic + BM25 search (RBAC filtered)
    RAG-->>API: Authorized tools & JSON Schemas
    API->>FW: Inspect args, annotations, schema drift & policy
    alt Policy requires approval
        FW-->>API: stage Approval + Execution (awaiting_approval)
        API->>DB: Persist AgentCheckpoint state
        API-->>User: Suspended (pendingApprovalId)
        User->>API: POST /approvals/{id}/approve
        API->>DB: Verify approval hash & reload checkpoint
    end
    API->>MCP: Execute tool via MCP SDK ClientSession
    MCP-->>API: Structured result
    API-->>User: Grounded summary + Execution IDs + AuditLog
```

## Cross-Server DAG Workflow Pattern

```mermaid
flowchart LR
    T["Trigger Node"] --> PG["MCP Tool: pg-core.inspect_schema"]
    T --> Q["MCP Tool: pg-core.query_readonly"]
    PG --> LOGS["MCP Tool: obs-logs.search_logs"]
    Q --> LOGS
    LOGS --> TR["Safe AST Transform"]
    TR --> APR["Approval Gate (when mutating)"]
    APR --> OUT["Output Artifact"]
```
