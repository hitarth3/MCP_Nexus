from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from app.db.session import MongoDatabase


def utcnow() -> datetime:
    return datetime.now(UTC)


def _serialize_value(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _serialize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    return value


def _normalize_mongo_filter(filter_: dict[str, Any] | None) -> dict[str, Any]:
    if not filter_:
        return {}
    out: dict[str, Any] = {}
    for k, v in filter_.items():
        key = "_id" if k == "id" else k
        if key in ("$or", "$and") and isinstance(v, list):
            out[key] = [_normalize_mongo_filter(sub) if isinstance(sub, dict) else sub for sub in v]
        elif isinstance(v, dict):
            out[key] = {sk: _serialize_value(sv) for sk, sv in v.items()}
        else:
            out[key] = _serialize_value(v)
    return out


class MongoDocument(BaseModel):
    """Base Pydantic document model persisted in a MongoDB collection."""

    model_config = ConfigDict(arbitrary_types_allowed=True, validate_assignment=True, populate_by_name=True)

    collection_name: ClassVar[str]
    id: uuid.UUID = Field(default_factory=uuid.uuid4)

    def to_mongo(self) -> dict[str, Any]:
        raw = self.model_dump(mode="python")
        doc_id = raw.pop("id")
        payload: dict[str, Any] = {"_id": str(doc_id)}
        for k, v in raw.items():
            payload[k] = _serialize_value(v)
        return payload

    @classmethod
    def from_mongo(cls: type[TDoc], raw: dict[str, Any]) -> TDoc:
        data = dict(raw)
        if "_id" in data and "id" not in data:
            data["id"] = data.pop("_id")
        else:
            data.pop("_id", None)
        return cls.model_validate(data)


class TimestampMixin(BaseModel):
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


TDoc = TypeVar("TDoc", bound=MongoDocument)


async def find_one(
    db: MongoDatabase,
    model: type[TDoc],
    filter_: dict[str, Any] | None = None,
    *,
    sort: Sequence[tuple[str, int]] | None = None,
) -> TDoc | None:
    norm = _normalize_mongo_filter(filter_)
    if sort:
        cursor = db[model.collection_name].find(norm).sort(list(sort)).limit(1)
        docs = await cursor.to_list(length=1)
        return model.from_mongo(docs[0]) if docs else None
    raw = await db[model.collection_name].find_one(norm)
    return model.from_mongo(raw) if raw is not None else None


async def find_many(
    db: MongoDatabase,
    model: type[TDoc],
    filter_: dict[str, Any] | None = None,
    *,
    sort: Sequence[tuple[str, int]] | None = None,
    skip: int = 0,
    limit: int = 0,
) -> list[TDoc]:
    norm = _normalize_mongo_filter(filter_)
    cursor = db[model.collection_name].find(norm)
    if sort:
        cursor = cursor.sort(list(sort))
    if skip > 0:
        cursor = cursor.skip(skip)
    if limit > 0:
        cursor = cursor.limit(limit)
    rows = await cursor.to_list(length=limit if limit > 0 else None)
    return [model.from_mongo(r) for r in rows]


async def count_docs(
    db: MongoDatabase,
    model: type[TDoc],
    filter_: dict[str, Any] | None = None,
) -> int:
    norm = _normalize_mongo_filter(filter_)
    return int(await db[model.collection_name].count_documents(norm))


async def insert_doc(db: MongoDatabase, doc: TDoc) -> TDoc:
    await db[doc.collection_name].insert_one(doc.to_mongo())
    return doc


async def insert_many_docs(db: MongoDatabase, docs: Sequence[TDoc]) -> None:
    if not docs:
        return
    coll_name = docs[0].collection_name
    await db[coll_name].insert_many([d.to_mongo() for d in docs])


async def save_doc(db: MongoDatabase, doc: TDoc, *, touch_updated_at: bool = True) -> TDoc:
    if touch_updated_at and isinstance(doc, TimestampMixin):
        doc.updated_at = utcnow()
    await db[doc.collection_name].replace_one({"_id": str(doc.id)}, doc.to_mongo(), upsert=True)
    return doc


async def update_fields(
    db: MongoDatabase,
    model: type[TDoc],
    filter_: dict[str, Any],
    updates: dict[str, Any],
) -> int:
    norm_filter = _normalize_mongo_filter(filter_)
    serialized_updates = {k: _serialize_value(v) for k, v in updates.items()}
    res = await db[model.collection_name].update_many(norm_filter, {"$set": serialized_updates})
    return int(res.modified_count)


async def delete_doc(db: MongoDatabase, model: type[TDoc], doc_id: uuid.UUID | str) -> bool:
    res = await db[model.collection_name].delete_one({"_id": str(doc_id)})
    return int(res.deleted_count) > 0


async def delete_many_docs(
    db: MongoDatabase,
    model: type[TDoc],
    filter_: dict[str, Any],
) -> int:
    norm = _normalize_mongo_filter(filter_)
    res = await db[model.collection_name].delete_many(norm)
    return int(res.deleted_count)
