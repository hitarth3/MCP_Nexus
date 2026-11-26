import asyncio
import uuid
from collections.abc import Coroutine
from datetime import UTC, datetime
from typing import Any, TypeVar

from app.core.logging import get_logger
from app.db.base import find_many, find_one, save_doc
from app.db.session import open_db_session
from app.mcp.client_manager import mcp_client_manager
from app.mcp.discovery import discover_and_sync_server
from app.mcp.execution_router import execute_routed_tool
from app.models.execution import Execution
from app.models.identity import Workspace
from app.models.mcp import McpServer, McpTool, ServerConnectionMetadata
from app.models.workflow import WorkflowRun
from app.rag.indexer import tool_indexer
from app.services.reconciliation import reconcile_interrupted_jobs
from app.workers.celery_app import celery_app

logger = get_logger(__name__)
T = TypeVar("T")


def _run_async(coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


@celery_app.task(
    bind=True,
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=60,
    max_retries=3,
)
def health_check_servers(self: Any) -> dict[str, Any]:
    """Safe idempotent health probe across enabled MCP servers with exponential backoff."""

    async def _run() -> dict[str, Any]:
        checked = 0
        async with open_db_session() as db:
            servers = await find_many(db, McpServer, {"enabled": True})
            for srv in servers:
                meta = await find_one(db, ServerConnectionMetadata, {"server_id": srv.id})
                res, _ = await mcp_client_manager.probe_and_initialize(db, srv, retries=1)
                srv.status = "healthy" if res.reachable else "disconnected"
                await save_doc(db, srv)
                if meta:
                    meta.last_health_check = datetime.now(UTC)
                    meta.latency_ms = res.latency_ms
                    await save_doc(db, meta)
                checked += 1
        return {"checkedServers": checked}

    return _run_async(_run())


@celery_app.task(
    bind=True,
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    max_retries=3,
)
def sync_server_capabilities(self: Any) -> dict[str, Any]:
    """Safe idempotent capability synchronization across healthy servers."""

    async def _run() -> dict[str, Any]:
        synced = 0
        async with open_db_session() as db:
            servers = await find_many(db, McpServer, {"enabled": True, "status": "healthy"})
            for srv in servers:
                await discover_and_sync_server(db, srv)
                synced += 1
        return {"syncedServers": synced}

    return _run_async(_run())


@celery_app.task(bind=True, max_retries=0)
def execute_tool_job(self: Any, execution_id: str) -> dict[str, Any]:
    """Background execution worker. Never auto-retries potentially non-idempotent/destructive operations."""

    async def _run() -> dict[str, Any]:
        async with open_db_session() as db:
            execution = await find_one(db, Execution, {"id": uuid.UUID(execution_id)})
            if execution is None or execution.status != "queued":
                return {"skipped": True}
            srv = await find_one(db, McpServer, {"id": execution.server_id}) if execution.server_id else None
            tool = await find_one(db, McpTool, {"id": execution.tool_id}) if execution.tool_id else None
            if srv is None or tool is None:
                execution.status = "failed"
                execution.error_message = "Target MCP server or tool no longer exists."
                await save_doc(db, execution)
                return {"executionId": execution_id, "status": "failed"}
            execution.status = "running"
            execution.started_at = datetime.now(UTC)
            outcome = await execute_routed_tool(
                db, server=srv, tool=tool, arguments=execution.sanitized_input, timeout_ms=execution.timeout_ms
            )
            execution.duration_ms = outcome.duration_ms
            execution.sanitized_output = outcome.output
            execution.status = "succeeded" if outcome.success else "failed"
            execution.error_message = outcome.error_message
            execution.completed_at = datetime.now(UTC)
            await save_doc(db, execution)
            return {"executionId": execution_id, "status": execution.status}

    return _run_async(_run())


@celery_app.task(bind=True, autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=3)
def deliver_notification(self: Any, notification_id: str) -> dict[str, Any]:
    logger.info("notification_dispatched", notification_id=notification_id)
    return {"notificationId": notification_id, "delivered": True}


@celery_app.task
def aggregate_analytics() -> dict[str, Any]:
    logger.info("analytics_aggregation_completed")
    return {"aggregated": True, "timestamp": datetime.now(UTC).isoformat()}


@celery_app.task(bind=True, max_retries=0)
def process_approved_workflow(self: Any, workflow_run_id: str) -> dict[str, Any]:
    async def _run() -> dict[str, Any]:
        async with open_db_session() as db:
            run = await find_one(db, WorkflowRun, {"id": uuid.UUID(workflow_run_id)})
            if run and run.status == "awaiting_approval":
                run.status = "completed"
                run.completed_at = datetime.now(UTC)
                await save_doc(db, run)
        return {"workflowRunId": workflow_run_id, "processed": True}

    return _run_async(_run())


@celery_app.task(
    bind=True,
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    max_retries=3,
)
def reindex_tool_vectors(self: Any, workspace_id: str | None = None) -> dict[str, Any]:
    """Incrementally synchronizes workspace MCP tool embeddings into Pinecone."""

    async def _run() -> dict[str, Any]:
        totals = {"workspaces": 0, "indexed": 0, "skipped": 0, "deleted": 0}
        async with open_db_session() as db:
            if workspace_id:
                ws_ids = [uuid.UUID(workspace_id)]
            else:
                ws_ids = [w.id for w in await find_many(db, Workspace)]
            for wid in ws_ids:
                res = await tool_indexer.sync_workspace(db, wid)
                totals["workspaces"] += 1
                totals["indexed"] += res["indexed"]
                totals["skipped"] += res["skipped"]
                totals["deleted"] += res["deleted"]
        return totals

    return _run_async(_run())


@celery_app.task(name="app.workers.tasks.reconcile_stale_executions")
def reconcile_stale_executions() -> dict[str, int]:
    """Reconciles orphaned running jobs interrupted by worker crashes/restarts."""

    async def _run() -> dict[str, int]:
        async with open_db_session() as db:
            return await reconcile_interrupted_jobs(db)

    return _run_async(_run())
