import copy
import math
import time
from typing import Any

from pinecone import Pinecone, ServerlessSpec

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def _sanitize_pinecone_metadata(payload: dict[str, Any]) -> dict[str, str | int | float | bool | list[str]]:
    """Pinecone metadata values must be str, int, float, bool, or list[str] (no None or nested dicts)."""
    cleaned: dict[str, str | int | float | bool | list[str]] = {}
    for k, v in payload.items():
        if v is None:
            continue
        if isinstance(v, bool | int | float):
            cleaned[k] = v
        elif isinstance(v, str):
            cleaned[k] = v[:4000] if k == "document_text" else v[:1000]
        elif isinstance(v, list):
            cleaned[k] = [str(item) for item in v]
        else:
            cleaned[k] = str(v)[:1000]
    return cleaned


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return dot / (na * nb)


class _InMemoryPineconeIndex:
    """In-memory Pinecone-compatible vector index for isolated unit tests and offline fallback."""

    def __init__(self) -> None:
        # namespace -> vector_id -> (values, metadata)
        self._namespaces: dict[str, dict[str, tuple[list[float], dict[str, Any]]]] = {}

    def upsert(self, vectors: list[dict[str, Any]], *, namespace: str) -> None:
        ns = self._namespaces.setdefault(namespace, {})
        for vec in vectors:
            ns[str(vec["id"])] = (list(vec["values"]), copy.deepcopy(dict(vec.get("metadata") or {})))

    def delete(self, *, ids: list[str], namespace: str) -> None:
        ns = self._namespaces.get(namespace)
        if not ns:
            return
        for vid in ids:
            ns.pop(str(vid), None)

    def scroll_payloads(self, *, namespace: str, server_id: str | None = None) -> dict[str, dict[str, Any]]:
        ns = self._namespaces.get(namespace, {})
        out: dict[str, dict[str, Any]] = {}
        for vid, (_, meta) in ns.items():
            if server_id and meta.get("server_id") != server_id:
                continue
            out[vid] = copy.deepcopy(meta)
        return out

    def query(
        self,
        *,
        namespace: str,
        vector: list[float],
        top_k: int,
        include_disabled: bool = False,
    ) -> list[tuple[str, float]]:
        ns = self._namespaces.get(namespace, {})
        scored: list[tuple[str, float]] = []
        for vid, (vec_vals, meta) in ns.items():
            if not include_disabled and not bool(meta.get("enabled", True)):
                continue
            sim = max(0.0, _cosine_similarity(vector, vec_vals))
            scored.append((vid, sim))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]

    def clear(self) -> None:
        self._namespaces.clear()


class PineconeStoreManager:
    """Manages Pinecone Serverless vector index lifecycle with automatic in-memory fallback for tests/offline mode."""

    def __init__(self) -> None:
        self._pc: Pinecone | None = None
        self._index: Any | None = None
        self._in_memory: _InMemoryPineconeIndex | None = None
        self._initialized_indexes: set[str] = set()

    def _use_memory(self) -> bool:
        settings = get_settings()
        return settings.pinecone_in_memory or not settings.pinecone_api_key.strip()

    def reset_in_memory(self) -> None:
        self._pc = None
        self._index = None
        self._initialized_indexes.clear()
        self._in_memory = _InMemoryPineconeIndex()

    def _get_memory_index(self) -> _InMemoryPineconeIndex:
        if self._in_memory is None:
            self._in_memory = _InMemoryPineconeIndex()
        return self._in_memory

    def ensure_index(self, index_name: str | None = None) -> str:
        settings = get_settings()
        name = index_name or settings.pinecone_index_name
        if self._use_memory():
            self._get_memory_index()
            return name

        if name in self._initialized_indexes and self._index is not None:
            return name

        try:
            if self._pc is None:
                self._pc = Pinecone(api_key=settings.pinecone_api_key.strip())

            if settings.pinecone_index_host:
                self._index = self._pc.Index(host=settings.pinecone_index_host.strip())
                self._initialized_indexes.add(name)
                return name

            if not self._pc.has_index(name):
                self._pc.create_index(
                    name=name,
                    dimension=settings.embedding_dimension,
                    metric="cosine",
                    spec=ServerlessSpec(
                        cloud=settings.pinecone_cloud,
                        region=settings.pinecone_region,
                    ),
                )
                for _ in range(30):
                    desc = self._pc.describe_index(name)
                    if desc.status and desc.status.get("ready"):
                        break
                    time.sleep(1.0)

            desc = self._pc.describe_index(name)
            self._index = self._pc.Index(host=desc.host)
            self._initialized_indexes.add(name)
            return name
        except Exception as exc:
            logger.info("Pinecone index %s unreachable (%s); falling back to in-memory vector store", name, exc)
            self._index = None
            self._get_memory_index()
            return name

    def upsert_vectors(
        self,
        records: list[tuple[str, list[float], dict[str, Any]]],
        *,
        workspace_id: str,
        index_name: str | None = None,
    ) -> None:
        if not records:
            return
        self.ensure_index(index_name)
        formatted = [
            {"id": vid, "values": vec, "metadata": _sanitize_pinecone_metadata(payload)}
            for vid, vec, payload in records
        ]
        if self._index is None:
            self._get_memory_index().upsert(formatted, namespace=workspace_id)
            return

        for i in range(0, len(formatted), 100):
            self._index.upsert(vectors=formatted[i : i + 100], namespace=workspace_id)

    def delete_vectors_by_ids(
        self,
        vector_ids: list[str],
        *,
        workspace_id: str,
        index_name: str | None = None,
    ) -> None:
        if not vector_ids:
            return
        self.ensure_index(index_name)
        if self._index is None:
            self._get_memory_index().delete(ids=vector_ids, namespace=workspace_id)
            return

        for i in range(0, len(vector_ids), 500):
            self._index.delete(ids=vector_ids[i : i + 500], namespace=workspace_id)

    def delete_by_server(
        self,
        workspace_id: str,
        server_id: str,
        *,
        index_name: str | None = None,
    ) -> None:
        payloads = self.scroll_payloads(workspace_id=workspace_id, server_id=server_id, index_name=index_name)
        if payloads:
            self.delete_vectors_by_ids(list(payloads.keys()), workspace_id=workspace_id, index_name=index_name)

    def scroll_payloads(
        self,
        workspace_id: str,
        server_id: str | None = None,
        index_name: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        self.ensure_index(index_name)
        if self._index is None:
            return self._get_memory_index().scroll_payloads(namespace=workspace_id, server_id=server_id)

        all_ids: list[str] = []
        for id_batch in self._index.list(namespace=workspace_id):
            all_ids.extend(list(id_batch))

        found: dict[str, dict[str, Any]] = {}
        for i in range(0, len(all_ids), 100):
            chunk = all_ids[i : i + 100]
            resp = self._index.fetch(ids=chunk, namespace=workspace_id)
            vectors = resp.vectors if hasattr(resp, "vectors") else resp.get("vectors", {})
            for vid, vec_obj in vectors.items():
                meta = dict(vec_obj.metadata if hasattr(vec_obj, "metadata") else vec_obj.get("metadata") or {})
                if server_id and meta.get("server_id") != server_id:
                    continue
                found[str(vid)] = meta
        return found

    def query_vectors(
        self,
        *,
        workspace_id: str,
        query_vector: list[float],
        top_k: int,
        include_disabled: bool = False,
        index_name: str | None = None,
    ) -> list[tuple[str, float]]:
        self.ensure_index(index_name)
        if self._index is None:
            return self._get_memory_index().query(
                namespace=workspace_id,
                vector=query_vector,
                top_k=top_k,
                include_disabled=include_disabled,
            )

        flt = None if include_disabled else {"enabled": {"$eq": True}}
        resp = self._index.query(
            namespace=workspace_id,
            vector=query_vector,
            top_k=top_k,
            filter=flt,
            include_metadata=False,
        )
        matches = resp.matches if hasattr(resp, "matches") else resp.get("matches", [])
        return [(str(m.id if hasattr(m, "id") else m["id"]), max(0.0, float(m.score if hasattr(m, "score") else m["score"]))) for m in matches]


pinecone_store = PineconeStoreManager()
