from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any, Protocol

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.db.in_memory import InMemoryAsyncDatabase, InMemoryAsyncMongoClient

MongoDatabase = AsyncDatabase[dict[str, Any]] | InMemoryAsyncDatabase
MongoClientLike = AsyncMongoClient[dict[str, Any]] | InMemoryAsyncMongoClient


class _LoopKeyedPool:
    """Caches MongoDB clients per `(uri, event_loop_id)` to remain safe across pytest-asyncio and Celery runs."""

    def __init__(self) -> None:
        self._clients: dict[tuple[str, int], MongoClientLike] = {}
        self._memory_clients: dict[str, InMemoryAsyncMongoClient] = {}

    def get_client(self) -> MongoClientLike:
        settings = get_settings()
        uri = settings.effective_mongodb_uri
        if uri.startswith("memory://"):
            if uri not in self._memory_clients:
                self._memory_clients[uri] = InMemoryAsyncMongoClient(uri)
            return self._memory_clients[uri]

        try:
            loop_id = id(asyncio.get_running_loop())
        except RuntimeError:
            loop_id = 0

        key = (uri, loop_id)
        if key not in self._clients:
            self._clients[key] = AsyncMongoClient(
                uri,
                tz_aware=True,
                maxPoolSize=settings.mongodb_max_pool_size,
                minPoolSize=settings.mongodb_min_pool_size,
                serverSelectionTimeoutMS=settings.mongodb_server_selection_timeout_ms,
            )
        return self._clients[key]

    async def close_real_clients(self) -> None:
        for client in self._clients.values():
            await client.close()
        self._clients.clear()

    async def reset(self) -> None:
        await self.close_real_clients()
        self._memory_clients.clear()


class CollectionProtocol(Protocol):
    async def find_one(self, filter: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any] | None: ...


_pool = _LoopKeyedPool()


def get_mongo_client() -> MongoClientLike:
    return _pool.get_client()


def get_database() -> MongoDatabase:
    settings = get_settings()
    client = get_mongo_client()
    return client[settings.effective_mongodb_db_name]


async def get_db() -> AsyncGenerator[MongoDatabase, None]:
    yield get_database()


@asynccontextmanager
async def open_db_session() -> AsyncGenerator[MongoDatabase, None]:
    """Context manager for background workers, gateway handlers, and CLI scripts."""
    yield get_database()


async def close_mongo_clients() -> None:
    await _pool.close_real_clients()


async def reset_mongo_clients() -> None:
    await _pool.reset()
