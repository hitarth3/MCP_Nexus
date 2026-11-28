import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core.logging import get_logger, redact_sensitive
from app.db.base import find_many
from app.db.session import MongoDatabase
from app.models.mcp import McpPrompt, McpResource, McpServer, McpTool, ToolSchemaVersion
from app.rag.embeddings import embedding_service
from app.rag.store import pinecone_store

logger = get_logger(__name__)


def _schema_fields_summary(schema: dict[str, Any] | None) -> str:
    if not isinstance(schema, dict):
        return ""
    props = schema.get("properties")
    if not isinstance(props, dict):
        return ""
    parts: list[str] = []
    for field_name, meta in props.items():
        if isinstance(meta, dict):
            ftype = str(meta.get("type", "any"))
            fdesc = str(meta.get("description", ""))
            parts.append(f"{field_name} ({ftype}): {fdesc}".strip())
        else:
            parts.append(str(field_name))
    return "; ".join(parts)


def build_tool_document(
    tool: McpTool,
    server: McpServer,
    schema_version: ToolSchemaVersion | None,
    resources: list[McpResource],
    prompts: list[McpPrompt],
) -> tuple[str, dict[str, Any]]:
    """Constructs a redacted semantic document & metadata payload for Pinecone without credentials."""
    input_schema = schema_version.input_schema if schema_version else {}
    output_schema = schema_version.output_schema if schema_version else None
    schema_hash = schema_version.schema_hash if schema_version else ""

    safe_resources = [f"{r.name} ({r.uri}): {r.description}" for r in resources[:8]]
    safe_prompts = [f"{p.name}: {p.description}" for p in prompts[:6]]
    examples = tool.annotations.get("usageExamples", []) if isinstance(tool.annotations, dict) else []
    safe_examples = [str(redact_sensitive(ex)) for ex in examples[:3]] if isinstance(examples, list) else []

    doc_parts = [
        f"Tool: {tool.name} ({tool.namespaced_id})",
        f"Server: {server.name} namespace={server.namespace} trust={server.trust_level} tags={' '.join(server.tags)}",
        f"Operation: {tool.operation_type} Risk: {tool.risk_level}",
        f"Description: {tool.description}",
        f"Inputs: {_schema_fields_summary(input_schema)}",
    ]
    if output_schema:
        doc_parts.append(f"Outputs: {_schema_fields_summary(output_schema)}")
    if safe_resources:
        doc_parts.append(f"Related resources: {' | '.join(safe_resources)}")
    if safe_prompts:
        doc_parts.append(f"Related prompts: {' | '.join(safe_prompts)}")
    if safe_examples:
        doc_parts.append(f"Examples: {' | '.join(safe_examples)}")

    document_text = str(redact_sensitive("\n".join(doc_parts)))
    fingerprint_src = json.dumps(
        {
            "doc": document_text,
            "schema_hash": schema_hash,
            "enabled": server.enabled,
            "server_status": server.status,
            "operation_type": tool.operation_type,
            "risk_level": tool.risk_level,
            "permissions": sorted(tool.required_permissions or []),
        },
        sort_keys=True,
    )
    doc_hash = hashlib.sha256(fingerprint_src.encode("utf-8")).hexdigest()

    payload = {
        "tool_id": str(tool.id),
        "workspace_id": str(tool.workspace_id),
        "server_id": str(server.id),
        "server_name": server.name,
        "server_namespace": server.namespace,
        "server_status": server.status,
        "enabled": bool(server.enabled),
        "name": tool.name,
        "namespaced_id": tool.namespaced_id,
        "description": tool.description,
        "operation_type": tool.operation_type,
        "risk_level": tool.risk_level,
        "requires_approval": bool(tool.requires_approval),
        "required_permissions": list(tool.required_permissions or []),
        "schema_hash": schema_hash,
        "schema_version": schema_version.version if schema_version else 1,
        "document_text": document_text,
        "doc_hash": doc_hash,
        "indexed_at": datetime.now(UTC).isoformat(),
    }
    return document_text, payload


class ToolVectorIndexer:
    """Incremental Pinecone indexer for discovered MCP tools, schemas, and safe capability metadata."""

    async def sync_workspace(self, db: MongoDatabase, workspace_id: uuid.UUID) -> dict[str, int]:
        servers = {s.id: s for s in await find_many(db, McpServer, {"workspace_id": workspace_id})}
        return await self._sync_servers_subset(db, workspace_id, servers, scope_server_id=None)

    async def sync_server(self, db: MongoDatabase, server: McpServer) -> dict[str, int]:
        return await self._sync_servers_subset(
            db,
            server.workspace_id,
            {server.id: server},
            scope_server_id=str(server.id),
        )

    async def _sync_servers_subset(
        self,
        db: MongoDatabase,
        workspace_id: uuid.UUID,
        servers: dict[uuid.UUID, McpServer],
        scope_server_id: str | None,
    ) -> dict[str, int]:
        ws_str = str(workspace_id)
        existing_points = pinecone_store.scroll_payloads(
            workspace_id=ws_str,
            server_id=scope_server_id,
        )

        if not servers:
            if existing_points:
                pinecone_store.delete_vectors_by_ids(list(existing_points.keys()), workspace_id=ws_str)
            return {"indexed": 0, "skipped": 0, "deleted": len(existing_points)}

        server_ids = list(servers.keys())
        srv_id_strs = [str(sid) for sid in server_ids]
        tools = await find_many(
            db, McpTool, {"workspace_id": workspace_id, "server_id": {"$in": srv_id_strs}}
        )
        tool_ids = [str(t.id) for t in tools]

        latest_schemas: dict[uuid.UUID, ToolSchemaVersion] = {}
        if tool_ids:
            schema_rows = await find_many(
                db, ToolSchemaVersion, {"tool_id": {"$in": tool_ids}}, sort=[("version", -1)]
            )
            for row in schema_rows:
                latest_schemas.setdefault(row.tool_id, row)

        resources_by_server: dict[uuid.UUID, list[McpResource]] = {sid: [] for sid in server_ids}
        for res in await find_many(db, McpResource, {"server_id": {"$in": srv_id_strs}}):
            resources_by_server.setdefault(res.server_id, []).append(res)

        prompts_by_server: dict[uuid.UUID, list[McpPrompt]] = {sid: [] for sid in server_ids}
        for prm in await find_many(db, McpPrompt, {"server_id": {"$in": srv_id_strs}}):
            prompts_by_server.setdefault(prm.server_id, []).append(prm)

        active_ids: set[str] = set()
        docs_to_embed: list[str] = []
        payloads_to_upsert: list[dict[str, Any]] = []
        skipped = 0

        for tool in tools:
            srv = servers.get(tool.server_id)
            if srv is None:
                continue
            point_id = str(tool.id)
            active_ids.add(point_id)
            doc_text, payload = build_tool_document(
                tool=tool,
                server=srv,
                schema_version=latest_schemas.get(tool.id),
                resources=resources_by_server.get(srv.id, []),
                prompts=prompts_by_server.get(srv.id, []),
            )
            prev = existing_points.get(point_id)
            if prev and prev.get("doc_hash") == payload["doc_hash"]:
                skipped += 1
                continue
            docs_to_embed.append(doc_text)
            payloads_to_upsert.append(payload)

        if docs_to_embed:
            vectors = embedding_service.embed_batch(docs_to_embed)
            records = [
                (payload["tool_id"], vec, payload)
                for payload, vec in zip(payloads_to_upsert, vectors, strict=True)
            ]
            pinecone_store.upsert_vectors(records, workspace_id=ws_str)

        stale_ids = [pid for pid in existing_points if pid not in active_ids]
        if stale_ids:
            pinecone_store.delete_vectors_by_ids(stale_ids, workspace_id=ws_str)

        logger.info(
            "RAG tool index sync complete (workspace=%s indexed=%d skipped=%d deleted=%d)",
            workspace_id,
            len(payloads_to_upsert),
            skipped,
            len(stale_ids),
        )
        return {"indexed": len(payloads_to_upsert), "skipped": skipped, "deleted": len(stale_ids)}

    async def remove_server(self, workspace_id: uuid.UUID, server_id: uuid.UUID) -> None:
        pinecone_store.delete_by_server(str(workspace_id), str(server_id))


tool_indexer = ToolVectorIndexer()
