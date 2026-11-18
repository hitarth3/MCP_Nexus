import uuid
from datetime import datetime
from typing import Any, ClassVar

from pydantic import Field

from app.db.base import MongoDocument, TimestampMixin


class McpServer(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "mcp_servers"

    workspace_id: uuid.UUID
    name: str
    namespace: str
    description: str = ""
    transport: str  # stdio | streamable_http
    status: str = "disconnected"
    enabled: bool = True
    protocol_version: str = "2025-03-26"
    supports_lifecycle_init: bool = True
    trust_level: str = "internal"
    owner_team: str = "Platform Engineering"
    tags: list[str] = Field(default_factory=list)
    stdio_config: dict[str, Any] | None = None
    http_config: dict[str, Any] | None = None
    auth_config: dict[str, Any] | None = None
    is_mock_adapter: bool = False
    replica_group: str | None = None
    routing_priority: int = 100
    max_concurrency: int = 8


class ServerCredential(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "server_credentials"

    workspace_id: uuid.UUID
    server_id: uuid.UUID | None = None
    reference_uri: str
    label: str
    credential_type: str
    encrypted_secret: str
    masked_preview: str
    rotated_at: datetime | None = None


class ServerConnectionMetadata(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "server_connection_metadata"

    server_id: uuid.UUID
    latency_ms: int | None = None
    uptime_percent: float = 100.0
    last_health_check: datetime | None = None
    last_synced_at: datetime | None = None
    last_error: str | None = None
    latency_history: list[dict[str, Any]] = Field(default_factory=list)
    connection_phase: str = "configured"
    circuit_state: str = "closed"
    consecutive_failures: int = 0


class ServerCapability(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "server_capabilities"

    server_id: uuid.UUID
    capabilities_json: dict[str, Any] = Field(default_factory=dict)
    tool_count: int = 0
    resource_count: int = 0
    prompt_count: int = 0


class McpTool(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "tools"

    workspace_id: uuid.UUID
    server_id: uuid.UUID
    name: str
    namespaced_id: str
    description: str = ""
    operation_type: str = "read"
    risk_level: str = "low"
    requires_approval: bool = False
    required_permissions: list[str] = Field(default_factory=list)
    annotations: dict[str, Any] = Field(default_factory=dict)
    avg_latency_ms: int = 40
    total_calls_24h: int = 0
    success_rate: float = 100.0
    last_called_at: datetime | None = None
    tags: list[str] = Field(default_factory=list)
    schema_drift_detected: bool = False


class ToolSchemaVersion(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "tool_schema_versions"

    tool_id: uuid.UUID
    version: int = 1
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] | None = None
    schema_hash: str


class McpResource(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "resources"

    workspace_id: uuid.UUID
    server_id: uuid.UUID
    uri: str
    name: str
    description: str = ""
    mime_type: str = "text/plain"
    supports_subscription: bool = False
    subscribed: bool = False
    size_bytes: int | None = None
    preview_content: str = ""


class McpResourceTemplate(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "resource_templates"

    workspace_id: uuid.UUID
    server_id: uuid.UUID
    uri_template: str
    name: str
    description: str = ""
    mime_type: str = "application/json"


class McpPrompt(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "prompts"

    workspace_id: uuid.UUID
    server_id: uuid.UUID
    name: str
    description: str = ""
    arguments_json: list[dict[str, Any]] = Field(default_factory=list)
    template_preview: str = ""


class ProtocolMessage(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "protocol_messages"

    workspace_id: uuid.UUID
    server_id: uuid.UUID
    request_id: str
    direction: str = "outbound"
    method: str
    transport: str
    protocol_version: str
    duration_ms: int = 0
    status_code: int = 200
    is_write_operation: bool = False
    request_payload: dict[str, Any] = Field(default_factory=dict)
    response_payload: dict[str, Any] = Field(default_factory=dict)
    error_object: dict[str, Any] | None = None
