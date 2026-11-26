from datetime import UTC, datetime, timedelta

from app.core.logging import get_logger
from app.db.base import find_many, insert_doc, save_doc
from app.db.session import MongoDatabase
from app.models.execution import Execution, ExecutionEvent
from app.models.orchestration import AgentRun
from app.models.workflow import WorkflowRun

logger = get_logger(__name__)


async def reconcile_interrupted_jobs(db: MongoDatabase, *, stale_seconds: int = 120) -> dict[str, int]:
    """Marks orphaned 'running' executions/workflows/agent runs interrupted across worker restarts as timed_out."""
    cutoff = datetime.now(UTC) - timedelta(seconds=stale_seconds)
    exec_count = 0
    wf_count = 0
    agent_count = 0

    stale_execs = await find_many(db, Execution, {"status": "running", "updated_at": {"$lt": cutoff}})
    for ex in stale_execs:
        ex.status = "timed_out"
        ex.completed_at = datetime.now(UTC)
        ex.error_message = (
            "Execution interrupted by worker shutdown/restart; upstream outcome is ambiguous "
            "and was not automatically retried for safety."
        )
        await save_doc(db, ex)
        await insert_doc(
            db,
            ExecutionEvent(
                workspace_id=ex.workspace_id,
                execution_id=ex.id,
                from_status="running",
                to_status="timed_out",
                message=ex.error_message,
            ),
        )
        exec_count += 1

    stale_wfs = await find_many(db, WorkflowRun, {"status": "running", "updated_at": {"$lt": cutoff}})
    for wf in stale_wfs:
        wf.status = "failed"
        wf.completed_at = datetime.now(UTC)
        wf.error_message = "Workflow run interrupted after worker restart; ambiguous step not auto-replayed."
        await save_doc(db, wf)
        wf_count += 1

    stale_agents = await find_many(db, AgentRun, {"status": "running", "updated_at": {"$lt": cutoff}})
    for ag in stale_agents:
        ag.status = "failed"
        ag.error_message = "Agent orchestration interrupted after worker restart."
        await save_doc(db, ag)
        agent_count += 1

    if exec_count or wf_count or agent_count:
        logger.warning(
            "reconciled_interrupted_jobs executions=%d workflows=%d agents=%d",
            exec_count,
            wf_count,
            agent_count,
        )
    return {"executions": exec_count, "workflows": wf_count, "agents": agent_count}
