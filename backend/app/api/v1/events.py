from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status

from app.db.session import open_db_session
from app.observability.realtime import realtime_bus
from app.security.rbac import Principal, require_permission, resolve_principal_from_token

router = APIRouter(tags=["Realtime Events"])


@router.get("/events/missed")
async def get_missed_events(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    since: str | None = None,
) -> dict:
    return {
        "workspaceId": principal.workspace_id,
        "events": realtime_bus.get_missed_events(principal.workspace_id, since=since),
    }


@router.websocket("/ws/events")
async def websocket_events(
    websocket: WebSocket,
    token: str = Query(...),
    workspace_id: str | None = Query(default=None),
) -> None:
    async with open_db_session() as db:
        try:
            principal = await resolve_principal_from_token(token, db, requested_workspace_id=workspace_id)
        except HTTPException:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

    await realtime_bus.connect(principal.workspace_id, websocket)
    try:
        await websocket.send_json(
            {
                "type": "connection.established",
                "workspaceId": principal.workspace_id,
                "role": principal.role,
            }
        )
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        realtime_bus.disconnect(principal.workspace_id, websocket)
