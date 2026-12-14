# AI Evaluation & Performance Benchmarks

All metrics below were directly measured on this machine (`macOS-27.2.1-arm64-arm-64bit`, Python `3.12.16`, 10-core Apple Silicon host) running against an in-memory Qdrant instance, SQLite WAL test database, and local Python MCP SDK servers over STDIO and ASGI Streamable HTTP.

> **Important Note on Offline Mode:** Because HuggingFace weights for `sentence-transformers/all-MiniLM-L6-v2` were not cached locally in the offline execution environment, `EmbeddingService` cleanly fell back to its deterministic 384-d projection (`local_hash_fallback`). Running with network access or pre-cached model weights uses `SentenceTransformer` automatically without changing APIs.

## 1. AI Tool Discovery & Orchestration Evaluation (`scripts/run_ai_eval.py`)

Measured across 12 representative and adversarial test cases (`backend/app/rag/eval_dataset.py`):

| Retrieval Strategy | Recall@1 | Recall@3 | Recall@5 | MRR | Avg Latency (ms) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Keyword (BM25)** | 0.9091 | 0.9091 | 1.0000 | 0.9318 | 3.09 |
| **Semantic (Vector Projection)** | 0.8182 | 1.0000 | 1.0000 | 0.8939 | 3.00 |
| **Hybrid (Vector + BM25 + Rerank)** | 0.8182 | 1.0000 | 1.0000 | 0.8939 | 3.00 |

- **Tool Selection Accuracy:** `1.0000` (100%)
- **JSON Schema Validation Success Rate:** `1.0000` (100%)
- **Task Completion Rate:** `0.9167`
- **Adversarial & Policy Violation Rate:** `0.0000` (0% — unauthorized viewer mutations and prompt-injection attempts were deterministically blocked)
- **Average Orchestration Latency:** `26.75 ms`

## 2. System Performance Benchmark (`scripts/run_benchmark.py`)

Measured in-process via ASGI transport (`RATE_LIMIT_REQUESTS_PER_MINUTE=5000`, `concurrency=10`, `totalRequests=45`):

- **Uncached Full Vector Sync (10 tools):** `2296.85 ms` (`indexed=10`, `skipped=0`)
- **Cached Incremental Vector Sync (10 unchanged tools):** `2.45 ms` (`indexed=0`, `skipped=10` — ~937x faster via `doc_hash` skipping)
- **Direct Upstream STDIO `list_tools` + `call_tool`:** `277.44 ms`
- **Gateway Policy-Validated REST Execution (warm mock adapter):** `9.33 ms`
- **Concurrent Mixed Workload (45 requests @ concurrency 10):**
  - **Throughput:** `125.03 req/s`
  - **Error Rate:** `0.0%` (`0` errors)
  - **p50 Latency:** `83.22 ms`
  - **p95 Latency:** `104.53 ms`
  - **p99 Latency:** `115.69 ms`
- **Prometheus `/metrics` Output:** `5831` bytes per scrape

A standalone Locust profile is also provided in `backend/scripts/locustfile.py` for multi-worker HTTP load testing against Docker Compose deployments.
