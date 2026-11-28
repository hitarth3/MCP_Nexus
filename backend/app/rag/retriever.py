import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from app.db.session import MongoDatabase
from app.models.governance import Policy
from app.models.mcp import McpServer, McpTool, ToolSchemaVersion
from app.rag.embeddings import embedding_service, tokenize_text
from app.rag.indexer import build_tool_document, tool_indexer
from app.rag.store import pinecone_store
from app.repositories.workspace_repo import WorkspaceRepository
from app.security.policy_engine import evaluate_policies
from app.security.rbac import Principal

RetrievalMode = Literal["hybrid", "semantic", "keyword"]


@dataclass
class RetrievedTool:
    tool_id: str
    server_id: str
    server_name: str
    server_namespace: str
    server_status: str
    name: str
    namespaced_id: str
    description: str
    operation_type: str
    risk_level: str
    requires_approval: bool
    policy_effect: str
    policy_reason: str
    schema_hash: str
    schema_version: int
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    required_permissions: list[str]
    annotations: dict[str, Any]
    avg_latency_ms: int
    total_calls_24h: int
    success_rate: float
    tags: list[str]
    semantic_score: float
    lexical_score: float
    score: float
    matched_terms: list[str] = field(default_factory=list)


def _bm25_lexical_score(query_tokens: list[str], document_text: str, idf_weights: dict[str, float]) -> tuple[float, list[str]]:
    if not query_tokens or not document_text:
        return 0.0, []
    doc_tokens = tokenize_text(document_text)
    if not doc_tokens:
        return 0.0, []
    tf: dict[str, int] = {}
    for tok in doc_tokens:
        tf[tok] = tf.get(tok, 0) + 1

    k1 = 1.4
    b = 0.65
    avg_dl = 42.0
    dl = len(doc_tokens)
    score = 0.0
    matched: list[str] = []
    seen_q: set[str] = set()
    for qt in query_tokens:
        if qt in seen_q:
            continue
        seen_q.add(qt)
        freq = tf.get(qt, 0)
        if freq > 0:
            idf = idf_weights.get(qt, 1.0)
            denom = freq + k1 * (1 - b + b * (dl / avg_dl))
            score += idf * ((freq * (k1 + 1)) / denom)
            if not qt.startswith("__cluster_"):
                matched.append(qt)
    max_possible = sum(idf_weights.get(t, 1.0) for t in seen_q) * 1.5
    norm_score = min(1.0, score / max(1.0, max_possible))
    return norm_score, matched


def _required_exec_permission(operation_type: str) -> str:
    if operation_type in ("write", "destructive"):
        return "tools:execute_write"
    return "tools:execute_read"


class HybridToolRetriever:
    """Hybrid semantic + lexical MCP tool discovery with strict RBAC and PolicyEngine filtering."""

    async def search(
        self,
        db: MongoDatabase,
        principal: Principal,
        query: str,
        *,
        top_k: int = 8,
        mode: RetrievalMode = "hybrid",
        server_ids: list[str] | None = None,
        risk_levels: list[str] | None = None,
        operation_types: list[str] | None = None,
        include_disabled: bool = False,
        enforce_executable_auth: bool = False,
        sync_before_search: bool = True,
    ) -> tuple[list[RetrievedTool], dict[str, Any]]:
        started = time.perf_counter()
        ws_uuid = uuid.UUID(principal.workspace_id)
        repo = WorkspaceRepository(db, ws_uuid)

        if sync_before_search:
            await tool_indexer.sync_workspace(db, ws_uuid)

        rows = await repo.list_tools(sort_by="calls")
        policies: list[Policy] = await repo.list_policies()

        tool_records: dict[str, tuple[McpTool, McpServer, ToolSchemaVersion | None]] = {}
        for tool, server, schema_ver in rows:
            if not include_disabled and not server.enabled:
                continue
            if server_ids and str(server.id) not in server_ids and "all" not in server_ids:
                continue
            if risk_levels and tool.risk_level not in risk_levels and "all" not in risk_levels:
                continue
            if operation_types and tool.operation_type not in operation_types and "all" not in operation_types:
                continue
            tool_records[str(tool.id)] = (tool, server, schema_ver)

        if not tool_records:
            return [], {"mode": mode, "latencyMs": 0, "candidateCount": 0, "embeddingProvider": embedding_service.active_provider}

        # Policy & RBAC authorization check
        authorized_records: dict[str, tuple[McpTool, McpServer, ToolSchemaVersion | None, str, str]] = {}
        for tid, (tool, server, schema_ver) in tool_records.items():
            needed_perm = _required_exec_permission(tool.operation_type)
            has_role_perm = needed_perm in principal.permissions or "tools:execute_read" in principal.permissions
            if enforce_executable_auth and needed_perm not in principal.permissions:
                continue
            decision = evaluate_policies(
                policies=policies,
                role=principal.role,
                operation_type=tool.operation_type,
                risk_level=tool.risk_level,
                server_namespace=server.namespace,
                tool_name=tool.name,
                tool_requires_approval=tool.requires_approval,
            )
            if enforce_executable_auth and decision.decision == "deny":
                continue
            effect = decision.decision if has_role_perm else "deny"
            policy_label = decision.matched_policy.name if decision.matched_policy else decision.decision
            reason = f"Policy: {policy_label}" if has_role_perm else f"Missing permission {needed_perm}"
            authorized_records[tid] = (tool, server, schema_ver, effect, reason)

        if not authorized_records:
            return [], {"mode": mode, "latencyMs": 0, "candidateCount": 0, "embeddingProvider": embedding_service.active_provider}

        # Build corpus documents for lexical IDF + exact fallback
        doc_map: dict[str, str] = {}
        for tid, (tool, server, schema_ver, _, _) in authorized_records.items():
            doc_text, _ = build_tool_document(tool, server, schema_ver, [], [])
            doc_map[tid] = doc_text

        query_tokens = tokenize_text(query)
        df_counts: dict[str, int] = {}
        for doc in doc_map.values():
            for tok in set(tokenize_text(doc)):
                df_counts[tok] = df_counts.get(tok, 0) + 1
        num_docs = max(1, len(doc_map))
        idf_weights = {tok: math.log((num_docs + 1.0) / (df + 0.5)) + 0.5 for tok, df in df_counts.items()}

        # Vector similarity via Pinecone
        semantic_scores: dict[str, float] = {}
        if mode in ("hybrid", "semantic") and query.strip():
            q_vec = embedding_service.embed_query(query)
            hits = pinecone_store.query_vectors(
                workspace_id=principal.workspace_id,
                query_vector=q_vec,
                top_k=max(top_k * 3, len(authorized_records)),
                include_disabled=include_disabled,
            )
            for vid, score in hits:
                semantic_scores[vid] = score

        # Score fusion + lightweight reranking (tool name/namespace exact boost + healthy server boost)
        q_lower = query.lower().strip()
        ranked: list[RetrievedTool] = []
        for tid, (tool, server, schema_ver, effect, reason) in authorized_records.items():
            sem = semantic_scores.get(tid, 0.0)
            lex, matched = _bm25_lexical_score(query_tokens, doc_map[tid], idf_weights)

            if not q_lower:
                combined = 1.0
            elif mode == "semantic":
                combined = sem
            elif mode == "keyword":
                combined = lex
            else:
                # Hybrid RRF-inspired weighted linear fusion + rerank tie-breakers
                rerank_bonus = 0.0
                if tool.name.lower() in q_lower or server.namespace.lower() in q_lower:
                    rerank_bonus += 0.12
                if server.status == "healthy":
                    rerank_bonus += 0.03
                combined = 0.58 * sem + 0.37 * lex + rerank_bonus

            ranked.append(
                RetrievedTool(
                    tool_id=tid,
                    server_id=str(server.id),
                    server_name=server.name,
                    server_namespace=server.namespace,
                    server_status=server.status,
                    name=tool.name,
                    namespaced_id=tool.namespaced_id,
                    description=tool.description,
                    operation_type=tool.operation_type,
                    risk_level=tool.risk_level,
                    requires_approval=bool(tool.requires_approval or effect == "require_approval"),
                    policy_effect=effect,
                    policy_reason=reason,
                    schema_hash=schema_ver.schema_hash if schema_ver else "",
                    schema_version=schema_ver.version if schema_ver else 1,
                    input_schema=schema_ver.input_schema if schema_ver else {"type": "object", "properties": {}},
                    output_schema=schema_ver.output_schema if schema_ver else None,
                    required_permissions=list(tool.required_permissions or []),
                    annotations=dict(tool.annotations or {}),
                    avg_latency_ms=tool.avg_latency_ms,
                    total_calls_24h=tool.total_calls_24h,
                    success_rate=tool.success_rate,
                    tags=list(tool.tags or []),
                    semantic_score=round(sem, 4),
                    lexical_score=round(lex, 4),
                    score=round(combined, 4),
                    matched_terms=matched[:8],
                )
            )

        ranked.sort(key=lambda item: (item.score, item.total_calls_24h), reverse=True)
        latency_ms = int((time.perf_counter() - started) * 1000)
        return ranked[:top_k], {
            "mode": mode,
            "latencyMs": latency_ms,
            "candidateCount": len(authorized_records),
            "embeddingProvider": embedding_service.active_provider,
        }


tool_retriever = HybridToolRetriever()
