import uuid
from datetime import UTC, datetime
from typing import Any

from app.db.base import find_one, insert_doc
from app.db.session import MongoDatabase
from app.models.orchestration import AgentCheckpoint


class MongoAgentCheckpointer:
    """Persists LangGraph state transitions to MongoDB for durable audit and HITL suspend/resume."""

    async def save_checkpoint(
        self,
        db: MongoDatabase,
        *,
        workspace_id: uuid.UUID,
        agent_run_id: uuid.UUID,
        thread_id: str,
        node_name: str,
        state: dict[str, Any],
        parent_checkpoint_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AgentCheckpoint:
        ckpt_id = f"ckpt_{uuid.uuid4().hex[:16]}"
        sanitized_state = {k: v for k, v in state.items() if k != "api_key"}
        row = AgentCheckpoint(
            workspace_id=workspace_id,
            agent_run_id=agent_run_id,
            thread_id=thread_id,
            checkpoint_ns="langgraph",
            checkpoint_id=ckpt_id,
            parent_checkpoint_id=parent_checkpoint_id,
            node_name=node_name,
            state_json=sanitized_state,
            metadata_json=metadata or {},
            created_at=datetime.now(UTC),
        )
        await insert_doc(db, row)
        return row

    async def get_latest_checkpoint(
        self, db: MongoDatabase, *, workspace_id: uuid.UUID, agent_run_id: uuid.UUID
    ) -> AgentCheckpoint | None:
        return await find_one(
            db,
            AgentCheckpoint,
            {"workspace_id": workspace_id, "agent_run_id": agent_run_id},
            sort=[("created_at", -1)],
        )


agent_checkpointer = MongoAgentCheckpointer()
