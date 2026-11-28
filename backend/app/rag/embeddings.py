import hashlib
import math
import re
from collections import OrderedDict
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Domain-aligned lexical anchors to preserve semantic continuity when offline local_hash mode is active
_SEMANTIC_CLUSTERS: dict[str, tuple[str, ...]] = {
    "database": ("sql", "postgres", "postgresql", "query", "table", "schema", "column", "row", "revenue", "sales", "finance", "order"),
    "github": ("git", "repo", "repository", "issue", "pull", "pr", "commit", "branch", "diff", "code"),
    "logs": ("log", "error", "exception", "trace", "stacktrace", "latency", "metric", "health", "incident", "alert", "monitor"),
    "files": ("file", "path", "directory", "folder", "read", "search", "grep", "filesystem", "csv", "document"),
    "analytics": ("profile", "anomaly", "outlier", "statistic", "missing", "null", "quality", "distribution", "trend"),
    "http": ("api", "rest", "endpoint", "webhook", "fetch", "request", "http", "service"),
    "write": ("create", "update", "insert", "delete", "drop", "modify", "mutate", "post", "patch"),
}


def tokenize_text(text: str) -> list[str]:
    """Splits camelCase, snake_case, and punctuation into normalized lowercase tokens."""
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    raw_tokens = re.findall(r"[a-zA-Z0-9]+", expanded.lower())
    tokens: list[str] = []
    for tok in raw_tokens:
        if len(tok) >= 2:
            tokens.append(tok)
            for cluster_name, terms in _SEMANTIC_CLUSTERS.items():
                if tok in terms:
                    tokens.append(f"__cluster_{cluster_name}")
    return tokens


class EmbeddingService:
    """Computes normalized dense vector embeddings via Sentence Transformers with cache and offline fallback."""

    def __init__(self, max_cache_size: int = 2048) -> None:
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._max_cache_size = max_cache_size
        self._st_model: Any | None = None
        self._st_load_attempted = False
        self.active_provider = "uninitialized"

    def _load_sentence_transformer(self) -> Any | None:
        if self._st_load_attempted:
            return self._st_model
        self._st_load_attempted = True
        settings = get_settings()
        if settings.embedding_provider != "sentence_transformers":
            self.active_provider = "local_hash"
            return None
        try:
            from sentence_transformers import SentenceTransformer

            self._st_model = SentenceTransformer(settings.embedding_model_name, local_files_only=True)
            self.active_provider = "sentence_transformers"
            logger.info("Loaded SentenceTransformer model %s from local cache", settings.embedding_model_name)
        except Exception as exc:
            logger.info(
                "SentenceTransformer local model %s unavailable offline (%s); using deterministic projection fallback",
                settings.embedding_model_name,
                type(exc).__name__,
            )
            self._st_model = None
            self.active_provider = "local_hash_fallback"
        return self._st_model

    @staticmethod
    def _local_hash_embed(text: str, dim: int) -> list[float]:
        """Deterministic normalized 384-d semantic projection using tokens, clusters, and char trigrams."""
        vec = [0.0] * dim
        tokens = tokenize_text(text)
        features: list[tuple[str, float]] = [(tok, 1.0) for tok in tokens]

        # Character trigram features for partial match robustness
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        for idx in range(max(0, len(normalized) - 2)):
            trigram = normalized[idx : idx + 3]
            if trigram.strip():
                features.append((f"tri:{trigram}", 0.35))

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm <= 1e-12:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        settings = get_settings()
        dim = settings.embedding_dimension
        results: list[list[float] | None] = [None] * len(texts)
        uncached_indices: list[int] = []
        uncached_texts: list[str] = []

        for idx, text in enumerate(texts):
            key = hashlib.sha256(f"{settings.embedding_provider}:{dim}:{text}".encode()).hexdigest()
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                results[idx] = cached
            else:
                uncached_indices.append(idx)
                uncached_texts.append(text)

        if uncached_texts:
            model = self._load_sentence_transformer()
            computed: list[list[float]]
            if model is not None:
                raw = model.encode(uncached_texts, normalize_embeddings=True)
                computed = [[float(x) for x in row] for row in raw]
            else:
                if self.active_provider == "uninitialized":
                    self.active_provider = "local_hash"
                computed = [self._local_hash_embed(t, dim) for t in uncached_texts]

            for pos, vec in zip(uncached_indices, computed, strict=True):
                key = hashlib.sha256(f"{settings.embedding_provider}:{dim}:{texts[pos]}".encode()).hexdigest()
                self._cache[key] = vec
                if len(self._cache) > self._max_cache_size:
                    self._cache.popitem(last=False)
                results[pos] = vec

        return [r if r is not None else [0.0] * dim for r in results]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_batch([text])[0]


embedding_service = EmbeddingService()
