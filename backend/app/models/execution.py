import uuid
from datetime import datetime
from typing import Any, ClassVar

from pydantic import Field

from app.db.base import MongoDocument, TimestampMixin, utcnow


class Execution(MongoDocument, TimestampMixin):
    """Durable execution record preserving server & tool snapshots independently of server mutations."""

    collection_name: ClassVar[str] = "executions"

    workspace_id: uuid.UUID
    user_id: uuid.UUID | None = None
    user_name: str
    server_id: uuid.UUID | None = None
    server_name_snapshot: str
    server_namespace_snapshot: str
    tool_id: uuid.UUID | None = None
    tool_name_snapshot: str

    request_id: str
    correlation_id: str
    idempotency_key: str | None = None

    operation_type: str = "read"
    risk_level: str = "low"
    # queued | validating | awaiting_approval | running | succeeded | failed | cancelled | timed_out
    status: str = "queued"
    policy_decision: str = "allow"
    timeout_ms: int = 30000
    duration_ms: int | None = None
    source: str = "playground"

    arguments_hash: str
    sanitized_input: dict[str, Any] = Field(default_factory=dict)
    sanitized_output: dict[str, Any] | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ExecutionEvent(MongoDocument):
    collection_name: ClassVar[str] = "execution_events"

    workspace_id: uuid.UUID
    execution_id: uuid.UUID
    from_status: str | None = None
    to_status: str
    message: str = ""
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=utcnow)
