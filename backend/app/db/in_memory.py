"""Lightweight PyMongo-compatible async in-memory MongoDB engine for isolated testing (`memory://`)."""

from __future__ import annotations

import copy
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


def _ensure_tz_aware(val: Any) -> Any:
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=UTC)
    if isinstance(val, dict):
        return {k: _ensure_tz_aware(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_ensure_tz_aware(v) for v in val]
    return val


def _get_nested(doc: dict[str, Any], path: str) -> tuple[bool, Any]:
    cur: Any = doc
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _matches_operator(val: Any, exists: bool, op_dict: dict[str, Any]) -> bool:
    for op, target in op_dict.items():
        if op == "$in":
            if val not in target:
                return False
        elif op == "$nin":
            if val in target:
                return False
        elif op == "$ne":
            if val == target:
                return False
        elif op == "$lt":
            if not (exists and val is not None and val < target):
                return False
        elif op == "$lte":
            if not (exists and val is not None and val <= target):
                return False
        elif op == "$gt":
            if not (exists and val is not None and val > target):
                return False
        elif op == "$gte":
            if not (exists and val is not None and val >= target):
                return False
        elif op == "$exists":
            if bool(target) != exists:
                return False
        elif op == "$type":
            if target == "string" and not isinstance(val, str):
                return False
        elif op == "$regex":
            if not isinstance(val, str):
                return False
            flags = re.IGNORECASE if "i" in str(op_dict.get("$options", "")) else 0
            if re.search(str(target), val, flags=flags) is None:
                return False
        elif op == "$options":
            continue
        else:
            raise ValueError(f"Unsupported in-memory Mongo operator: {op}")
    return True


def _matches_filter(doc: dict[str, Any], filter_: dict[str, Any] | None) -> bool:
    if not filter_:
        return True
    for key, cond in filter_.items():
        if key == "$or":
            if not any(_matches_filter(doc, sub) for sub in cond):
                return False
            continue
        if key == "$and":
            if not all(_matches_filter(doc, sub) for sub in cond):
                return False
            continue
        exists, val = _get_nested(doc, key)
        if isinstance(cond, dict) and any(str(k).startswith("$") for k in cond):
            if not _matches_operator(val, exists, cond):
                return False
        else:
            if not exists or val != cond:
                return False
    return True


class DuplicateKeyError(Exception):
    """Raised when a unique index constraint is violated in the in-memory store."""


@dataclass
class InsertOneResult:
    inserted_id: Any


@dataclass
class InsertManyResult:
    inserted_ids: list[Any]


@dataclass
class UpdateResult:
    matched_count: int
    modified_count: int
    upserted_id: Any = None


@dataclass
class DeleteResult:
    deleted_count: int


@dataclass
class _IndexSpec:
    keys: list[tuple[str, int]]
    unique: bool = False
    partial_filter: dict[str, Any] | None = None
    name: str = ""


class InMemoryAsyncCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs
        self._sort_keys: list[tuple[str, int]] = []
        self._skip = 0
        self._limit = 0
        self._iter_idx = 0
        self._materialized: list[dict[str, Any]] | None = None

    def sort(self, key_or_list: str | Sequence[tuple[str, int]], direction: int = 1) -> InMemoryAsyncCursor:
        if isinstance(key_or_list, str):
            self._sort_keys = [(key_or_list, direction)]
        else:
            self._sort_keys = list(key_or_list)
        return self

    def skip(self, count: int) -> InMemoryAsyncCursor:
        self._skip = max(0, count)
        return self

    def limit(self, count: int) -> InMemoryAsyncCursor:
        self._limit = max(0, count)
        return self

    def _compute(self) -> list[dict[str, Any]]:
        if self._materialized is not None:
            return self._materialized
        items = list(self._docs)
        for field, direction in reversed(self._sort_keys):
            reverse = direction < 0

            def _key(d: dict[str, Any], f: str = field) -> tuple[bool, Any]:
                exists, val = _get_nested(d, f)
                if not exists or val is None:
                    return (False, "")
                return (True, val)

            items.sort(key=_key, reverse=reverse)
        if self._skip:
            items = items[self._skip :]
        if self._limit:
            items = items[: self._limit]
        self._materialized = [_ensure_tz_aware(copy.deepcopy(d)) for d in items]
        return self._materialized

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        items = self._compute()
        if length is not None and length > 0:
            return items[:length]
        return items

    def __aiter__(self) -> AsyncIterator[dict[str, Any]]:
        self._iter_idx = 0
        self._compute()
        return self

    async def __anext__(self) -> dict[str, Any]:
        items = self._compute()
        if self._iter_idx >= len(items):
            raise StopAsyncIteration
        item = items[self._iter_idx]
        self._iter_idx += 1
        return item


class InMemoryAsyncCollection:
    def __init__(self, name: str) -> None:
        self.name = name
        self._docs: list[dict[str, Any]] = []
        self._indexes: list[_IndexSpec] = []

    def _check_unique(self, candidate: dict[str, Any], *, ignore_id: Any = None) -> None:
        for existing in self._docs:
            if ignore_id is not None and existing.get("_id") == ignore_id:
                continue
            if existing.get("_id") == candidate.get("_id"):
                raise DuplicateKeyError(f"Duplicate _id '{candidate.get('_id')}' in '{self.name}'")
            for idx in self._indexes:
                if not idx.unique:
                    continue
                if idx.partial_filter:
                    if not _matches_filter(candidate, idx.partial_filter) or not _matches_filter(
                        existing, idx.partial_filter
                    ):
                        continue
                vals_c = tuple(_get_nested(candidate, k)[1] for k, _ in idx.keys)
                vals_e = tuple(_get_nested(existing, k)[1] for k, _ in idx.keys)
                if vals_c == vals_e:
                    raise DuplicateKeyError(f"Duplicate key on index '{idx.name}' in '{self.name}'")

    async def create_index(
        self,
        keys: str | Sequence[tuple[str, int]],
        *,
        unique: bool = False,
        partialFilterExpression: dict[str, Any] | None = None,
        name: str | None = None,
        **_: Any,
    ) -> str:
        key_list = [(keys, 1)] if isinstance(keys, str) else list(keys)
        idx_name = name or "_".join(f"{k}_{d}" for k, d in key_list)
        if not any(i.name == idx_name for i in self._indexes):
            self._indexes.append(
                _IndexSpec(keys=key_list, unique=unique, partial_filter=partialFilterExpression, name=idx_name)
            )
        return idx_name

    async def find_one(self, filter_: dict[str, Any] | None = None, **_: Any) -> dict[str, Any] | None:
        for doc in self._docs:
            if _matches_filter(doc, filter_):
                copied: dict[str, Any] = _ensure_tz_aware(copy.deepcopy(doc))
                return copied
        return None

    def find(self, filter_: dict[str, Any] | None = None, **_: Any) -> InMemoryAsyncCursor:
        matched = [d for d in self._docs if _matches_filter(d, filter_)]
        return InMemoryAsyncCursor(matched)

    async def count_documents(self, filter_: dict[str, Any] | None = None, **_: Any) -> int:
        return sum(1 for d in self._docs if _matches_filter(d, filter_))

    async def insert_one(self, document: dict[str, Any]) -> InsertOneResult:
        stored = _ensure_tz_aware(copy.deepcopy(document))
        self._check_unique(stored)
        self._docs.append(stored)
        return InsertOneResult(inserted_id=stored.get("_id"))

    async def insert_many(self, documents: Sequence[dict[str, Any]]) -> InsertManyResult:
        ids: list[Any] = []
        for doc in documents:
            res = await self.insert_one(doc)
            ids.append(res.inserted_id)
        return InsertManyResult(inserted_ids=ids)

    async def replace_one(
        self, filter_: dict[str, Any], replacement: dict[str, Any], *, upsert: bool = False
    ) -> UpdateResult:
        stored = _ensure_tz_aware(copy.deepcopy(replacement))
        for i, existing in enumerate(self._docs):
            if _matches_filter(existing, filter_):
                self._check_unique(stored, ignore_id=existing.get("_id"))
                self._docs[i] = stored
                return UpdateResult(matched_count=1, modified_count=1)
        if upsert:
            self._check_unique(stored)
            self._docs.append(stored)
            return UpdateResult(matched_count=0, modified_count=0, upserted_id=stored.get("_id"))
        return UpdateResult(matched_count=0, modified_count=0)

    def _apply_update(self, doc: dict[str, Any], update: dict[str, Any]) -> None:
        if "$set" in update:
            for k, v in update["$set"].items():
                doc[k] = _ensure_tz_aware(copy.deepcopy(v))
        if "$unset" in update:
            for k in update["$unset"]:
                doc.pop(k, None)

    async def update_one(
        self, filter_: dict[str, Any], update: dict[str, Any], *, upsert: bool = False
    ) -> UpdateResult:
        for i, existing in enumerate(self._docs):
            if _matches_filter(existing, filter_):
                candidate = copy.deepcopy(existing)
                self._apply_update(candidate, update)
                self._check_unique(candidate, ignore_id=existing.get("_id"))
                self._docs[i] = candidate
                return UpdateResult(matched_count=1, modified_count=1)
        if upsert:
            new_doc = {k: copy.deepcopy(v) for k, v in filter_.items() if not k.startswith("$") and not isinstance(v, dict)}
            self._apply_update(new_doc, update)
            self._check_unique(new_doc)
            self._docs.append(new_doc)
            return UpdateResult(matched_count=0, modified_count=0, upserted_id=new_doc.get("_id"))
        return UpdateResult(matched_count=0, modified_count=0)

    async def update_many(self, filter_: dict[str, Any], update: dict[str, Any]) -> UpdateResult:
        matched = 0
        for i, existing in enumerate(self._docs):
            if _matches_filter(existing, filter_):
                candidate = copy.deepcopy(existing)
                self._apply_update(candidate, update)
                self._check_unique(candidate, ignore_id=existing.get("_id"))
                self._docs[i] = candidate
                matched += 1
        return UpdateResult(matched_count=matched, modified_count=matched)

    async def delete_one(self, filter_: dict[str, Any]) -> DeleteResult:
        for i, existing in enumerate(self._docs):
            if _matches_filter(existing, filter_):
                self._docs.pop(i)
                return DeleteResult(deleted_count=1)
        return DeleteResult(deleted_count=0)

    async def delete_many(self, filter_: dict[str, Any]) -> DeleteResult:
        before = len(self._docs)
        self._docs = [d for d in self._docs if not _matches_filter(d, filter_)]
        return DeleteResult(deleted_count=before - len(self._docs))


class InMemoryAsyncDatabase:
    def __init__(self, name: str = "mcp_nexus_test") -> None:
        self.name = name
        self._collections: dict[str, InMemoryAsyncCollection] = {}

    def __getitem__(self, name: str) -> InMemoryAsyncCollection:
        if name not in self._collections:
            self._collections[name] = InMemoryAsyncCollection(name)
        return self._collections[name]

    async def command(self, cmd: str, **_: Any) -> dict[str, Any]:
        if cmd == "ping":
            return {"ok": 1.0}
        return {"ok": 1.0}

    def clear(self) -> None:
        self._collections.clear()


class InMemoryAsyncMongoClient:
    def __init__(self, uri: str = "memory://localhost/mcp_nexus_test") -> None:
        self.uri = uri
        self._dbs: dict[str, InMemoryAsyncDatabase] = {}

    def __getitem__(self, db_name: str) -> InMemoryAsyncDatabase:
        if db_name not in self._dbs:
            self._dbs[db_name] = InMemoryAsyncDatabase(db_name)
        return self._dbs[db_name]

    async def close(self) -> None:
        return None
