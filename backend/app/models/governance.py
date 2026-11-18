import uuid
from datetime import datetime
from typing import Any, ClassVar

from pydantic import Field

from app.db.base import MongoDocument, TimestampMixin, utcnow


class Policy(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "policies"

    workspace_id: uuid.UUID
    name: str
    description: str = ""
    enabled: bool = True
    effect: str  # allow | deny | require_approval
    priority: int = 50
    conditions_json: dict[str, Any] = Field(default_factory=dict)
    updated_by: str = "System"


class Approval(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "approvals"

    workspace_id: uuid.UUID
    execution_id: uuid.UUID | None = None
    server_id: uuid.UUID | None = None
    tool_id: uuid.UUID | None = None
    server_name: str
    tool_name: str
    requested_by_user_id: uuid.UUID | None = None
    requested_by: str
    requested_by_role: str
    correlation_id: str
    proposed_action: str
    arguments_json: dict[str, Any] = Field(default_factory=dict)
    arguments_hash: str
    risk_level: str = "high"
    affected_resources: list[str] = Field(default_factory=list)
    status: str = "pending"
    expires_at: datetime
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_reason: str | None = None
    consumed_at: datetime | None = None
    source: str = "playground"


class SecurityEvent(MongoDocument):
    collection_name: ClassVar[str] = "security_events"

    workspace_id: uuid.UUID
    event_type: str
    severity: str
    title: str
    description: str
    actor: str
    server_name: str
    tool_name: str | None = None
    correlation_id: str
    action_taken: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=utcnow)


class AuditLog(MongoDocument):
    collection_name: ClassVar[str] = "audit_logs"

    workspace_id: uuid.UUID
    actor: str
    actor_role: str
    action: str
    resource_type: str
    resource_name: str
    outcome: str = "success"
    correlation_id: str
    ip_address: str = "0.0.0.0"
    details_json: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=utcnow)
