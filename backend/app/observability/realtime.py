import asyncio
import json
from collections import deque
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from fastapi import WebSocket

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class RealtimeEventBus:
    """Distributes workspace-scoped realtime events over Redis Pub/Sub with in-process fallback."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}
        self._recent_events: dict[str, deque[dict[str, Any]]] = {}
        self._redis: aioredis.Redis | None = None
        self._listener_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        settings = get_settings()
        try:
            client = aioredis.from_url(settings.redis_url, decode_responses=True)
            await client.ping()  # type: ignore[misc]
            self._redis = client
            self._listener_task = asyncio.create_task(self._listen_redis())
            logger.info("realtime_redis_pubsub_connected")
        except Exception as exc:
            self._redis = None
            logger.warning("realtime_redis_unavailable_using_local_bus", reason=str(exc))

    async def stop(self) -> None:
        if self._listener_task:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
        if self._redis:
            await self._redis.aclose()

    async def _listen_redis(self) -> None:
        assert self._redis is not None
        pubsub = self._redis.pubsub()
        await pubsub.psubscribe("nexus:ws:*")
        async for message in pubsub.listen():
            if message.get("type") != "pmessage":
                continue
            try:
                event = json.loads(str(message["data"]))
                ws_id = str(event.get("workspaceId", ""))
                if ws_id:
                    await self._dispatch_local(ws_id, event)
            except Exception as exc:
                logger.warning("realtime_pubsub_parse_error", error=str(exc))

    async def connect(self, workspace_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.setdefault(workspace_id, set()).add(websocket)

    def disconnect(self, workspace_id: str, websocket: WebSocket) -> None:
        peers = self._connections.get(workspace_id)
        if peers and websocket in peers:
            peers.remove(websocket)

    async def publish(
        self,
        *,
        workspace_id: str,
        event_type: str,
        payload: dict[str, Any],
        correlation_id: str = "-",
    ) -> dict[str, Any]:
        event = {
            "id": f"evt-{int(datetime.now(UTC).timestamp() * 1000)}",
            "workspaceId": workspace_id,
            "type": event_type,
            "payload": payload,
            "correlationId": correlation_id,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        buf = self._recent_events.setdefault(workspace_id, deque(maxlen=200))
        buf.append(event)

        if self._redis is not None:
            try:
                await self._redis.publish(f"nexus:ws:{workspace_id}", json.dumps(event))
                return event
            except Exception as exc:
                logger.warning("realtime_redis_publish_failed_falling_back", error=str(exc))

        await self._dispatch_local(workspace_id, event)
        return event

    async def _dispatch_local(self, workspace_id: str, event: dict[str, Any]) -> None:
        peers = list(self._connections.get(workspace_id, set()))
        for ws in peers:
            try:
                await ws.send_json(event)
            except Exception:
                self.disconnect(workspace_id, ws)

    def get_missed_events(self, workspace_id: str, since: str | None = None) -> list[dict[str, Any]]:
        events = list(self._recent_events.get(workspace_id, []))
        if not since:
            return events[-50:]
        return [e for e in events if str(e.get("timestamp", "")) > since]


realtime_bus = RealtimeEventBus()
