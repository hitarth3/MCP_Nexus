import uuid
from datetime import datetime
from typing import Any, ClassVar

from pydantic import Field

from app.db.base import MongoDocument, TimestampMixin, utcnow


class Workflow(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "workflows"

    workspace_id: uuid.UUID
    name: str
    description: str = ""
    status: str = "draft"
    current_version: str = "0.1.0"
    updated_by: str = "System"
    nodes_json: list[dict[str, Any]] = Field(default_factory=list)
    edges_json: list[dict[str, Any]] = Field(default_factory=list)


class WorkflowVersion(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "workflow_versions"

    workflow_id: uuid.UUID
    version: str
    nodes_json: list[dict[str, Any]] = Field(default_factory=list)
    edges_json: list[dict[str, Any]] = Field(default_factory=list)
    created_by: str


class WorkflowRun(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "workflow_runs"

    workspace_id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_name: str
    version: str = "0.1.0"
    status: str = "running"
    duration_ms: int = 0
    triggered_by: str
    trigger_input_json: dict[str, Any] = Field(default_factory=dict)
    context_json: dict[str, Any] = Field(default_factory=dict)
    output_json: dict[str, Any] = Field(default_factory=dict)
    pending_approval_id: uuid.UUID | None = None
    correlation_id: str = ""
    error_message: str | None = None
    started_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None


class WorkflowStepRun(MongoDocument):
    collection_name: ClassVar[str] = "workflow_step_runs"

    workflow_run_id: uuid.UUID
    node_id: str
    node_label: str
    kind: str
    status: str = "completed"
    duration_ms: int = 0
    execution_id: uuid.UUID | None = None
    approval_id: uuid.UUID | None = None
    input_json: dict[str, Any] = Field(default_factory=dict)
    output_json: dict[str, Any] = Field(default_factory=dict)
    output_summary: str = ""
    attempt: int = 1
    error_message: str | None = None
