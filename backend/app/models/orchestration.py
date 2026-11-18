import uuid
from datetime import datetime
from typing import Any, ClassVar

from pydantic import Field

from app.db.base import MongoDocument, TimestampMixin, utcnow


class Conversation(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "conversations"

    workspace_id: uuid.UUID
    user_id: uuid.UUID | None = None
    title: str
    mode: str = "supervised_write"
    selected_server_ids: list[str] = Field(default_factory=list)


class Message(MongoDocument):
    collection_name: ClassVar[str] = "messages"

    conversation_id: uuid.UUID
    role: str
    content: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)


class AgentRun(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "agent_runs"

    workspace_id: uuid.UUID
    conversation_id: uuid.UUID
    status: str = "completed"
    task_prompt: str = ""
    model_provider: str = "deterministic"
    stages_json: list[dict[str, Any]] = Field(default_factory=list)
    retrieval_trace: list[dict[str, Any]] = Field(default_factory=list)
    plan_json: dict[str, Any] = Field(default_factory=dict)
    pending_approval_id: uuid.UUID | None = None
    error_message: str | None = None
    latency_ms: int = 0
    correlation_id: str = ""
    token_usage: int = 0
    is_mock_orchestrator: bool = False


class AgentCheckpoint(MongoDocument):
    collection_name: ClassVar[str] = "agent_checkpoints"

    workspace_id: uuid.UUID
    agent_run_id: uuid.UUID
    thread_id: str
    checkpoint_ns: str = ""
    checkpoint_id: str
    parent_checkpoint_id: str | None = None
    node_name: str | None = None
    state_json: dict[str, Any] = Field(default_factory=dict)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)


class ModelProviderConfig(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "model_provider_configs"

    workspace_id: uuid.UUID
    name: str
    provider_type: str  # openai_compatible | ollama
    base_url: str
    default_model: str
    encrypted_api_key: str | None = None
    api_key_preview: str | None = None
    enabled: bool = True
    is_default: bool = False
    timeout_seconds: int = 45
    updated_by: str = "System"


class Notification(MongoDocument):
    collection_name: ClassVar[str] = "notifications"

    workspace_id: uuid.UUID
    user_id: uuid.UUID | None = None
    title: str
    message: str
    severity: str = "info"
    read: bool = False
    link: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class ApplicationSetting(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "application_settings"

    workspace_id: uuid.UUID
    setting_key: str
    setting_value: dict[str, Any] = Field(default_factory=dict)
    updated_by: str = "System"
