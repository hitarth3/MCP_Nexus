import math
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.exceptions import AppError
from app.db.session import MongoDatabase, get_db
from app.repositories.workspace_repo import WorkspaceRepository
from app.schemas.common import PaginatedResponse
from app.schemas.governance import ExecutionEventOut, ExecutionOut, ToolExecuteRequest, ToolExecuteResponse
from app.security.rbac import Principal, require_permission
from app.services.execution_service import ExecutionLifecycleService
from app.services.mappers import map_approval, map_execution

router = APIRouter(prefix="/executions", tags=["Executions"])


@router.get("", response_model=PaginatedResponse[ExecutionOut])
async def list_executions(
    principal: Annotated[Principal, Depends(require_permission("tools:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
    search: str | None = None,
    status: str | None = None,
    page: int = 1,
    pageSize: int = 10,
) -> PaginatedResponse[ExecutionOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    items, total = await repo.list_executions(
        search=search, status=status, page=page, page_size=min(max(1, pageSize), 100)
    )
    return PaginatedResponse(
        items=[map_execution(e) for e in items],
        total=total,
        page=page,
        pageSize=pageSize,
        totalPages=max(1, math.ceil(total / pageSize)),
    )


@router.post("", response_model=ToolExecuteResponse, status_code=status.HTTP_202_ACCEPTED)
async def submit_execution_job(
    payload: ToolExecuteRequest,
    principal: Annotated[Principal, Depends(require_permission("tools:execute_read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ToolExecuteResponse:
    service = ExecutionLifecycleService(db, principal)
    execution, approval, blocked = await service.submit_execution(
        server_id=payload.serverId,
        tool_id=payload.toolId,
        arguments=payload.arguments,
        source=payload.source,
        idempotency_key=payload.idempotencyKey,
        timeout_ms=payload.timeoutMs,
    )
    return ToolExecuteResponse(
        execution=map_execution(execution),
        approvalCreated=map_approval(approval) if approval else None,
        blocked=blocked,
    )


@router.get("/{execution_id}", response_model=ExecutionOut)
async def get_execution(
    execution_id: str,
    principal: Annotated[Principal, Depends(require_permission("tools:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ExecutionOut:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    execution = await repo.get_execution(uuid.UUID(execution_id))
    if execution is None:
        raise AppError("EXECUTION_NOT_FOUND", "Execution not found", status_code=404)
    return map_execution(execution)


@router.get("/{execution_id}/events", response_model=list[ExecutionEventOut])
async def get_execution_events(
    execution_id: str,
    principal: Annotated[Principal, Depends(require_permission("tools:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[ExecutionEventOut]:
    repo = WorkspaceRepository(db, uuid.UUID(principal.workspace_id))
    events = await repo.list_execution_events(uuid.UUID(execution_id))
    return [
        ExecutionEventOut(
            id=str(ev.id),
            executionId=str(ev.execution_id),
            fromStatus=ev.from_status,
            toStatus=ev.to_status,
            message=ev.message,
            occurredAt=ev.occurred_at,
        )
        for ev in events
    ]


@router.post("/{execution_id}/cancel", response_model=ExecutionOut)
async def cancel_execution(
    execution_id: str,
    principal: Annotated[Principal, Depends(require_permission("tools:execute_read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ExecutionOut:
    service = ExecutionLifecycleService(db, principal)
    execution = await service.cancel_execution(execution_id)
    return map_execution(execution)
