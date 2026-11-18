from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import OperationType, RiskLevel, ServerStatus, TransportType


class ServerAuthConfig(BaseModel):
    mode: Literal["server_credentials", "per_user_oauth"] = "server_credentials"
    provider: Literal["google", "atlassian"] | None = None
    scopes: list[str] = Field(default_factory=list)


class StdioServerConfig(BaseModel):
    command: str = Field(min_length=1, max_length=200)
    args: list[str] = Field(default_factory=list)
    envRefs: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = None


class HttpServerConfig(BaseModel):
    endpointUrl: str = Field(min_length=8, max_length=500)
    authType: str = "none"
    credentialRef: str | None = None
    timeoutMs: int = Field(default=15000, ge=500, le=120000)
    headers: dict[str, str] | None = None


class ServerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    namespace: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9-]+$")
    description: str = Field(default="", max_length=500)
    transport: TransportType
    protocolVersion: str = "2025-03-26"
    ownerTeam: str = Field(default="Platform Engineering", min_length=2, max_length=100)
    tags: list[str] = Field(default_factory=list)
    stdioConfig: StdioServerConfig | None = None
    httpConfig: HttpServerConfig | None = None
    authConfig: ServerAuthConfig | None = None
    replicaGroup: str | None = None
    routingPriority: int = 100
    maxConcurrency: int = 8

    @model_validator(mode="after")
    def validate_transport_config(self) -> "ServerCreate":
        if self.transport == "stdio" and not self.stdioConfig:
            raise ValueError("stdioConfig is required when transport is stdio")
        if self.transport == "streamable_http" and not self.httpConfig:
            raise ValueError("httpConfig is required when transport is streamable_http")
        return self


class ServerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    protocolVersion: str | None = None
    ownerTeam: str | None = None
    tags: list[str] | None = None
    stdioConfig: StdioServerConfig | None = None
    httpConfig: HttpServerConfig | None = None
    authConfig: ServerAuthConfig | None = None
    replicaGroup: str | None = None
    routingPriority: int = 100
    maxConcurrency: int = 8


class ServerOut(BaseModel):
    id: str
    name: str
    namespace: str
    description: str
    transport: TransportType
    status: ServerStatus
    enabled: bool
    protocolVersion: str
    supportsLifecycleInit: bool
    trustLevel: str
    toolCount: int
    resourceCount: int
    promptCount: int
    latencyMs: int | None
    uptimePercent: float
    lastHealthCheck: datetime
    lastSyncedAt: datetime
    tags: list[str]
    ownerTeam: str
    stdioConfig: StdioServerConfig | None = None
    httpConfig: HttpServerConfig | None = None
    authConfig: ServerAuthConfig | None = None
    capabilities: dict[str, Any]
    latencyHistory: list[dict[str, Any]]
    connectionPhase: str = "configured"
    circuitState: str = "closed"
    replicaGroup: str | None = None
    routingPriority: int = 100
    maxConcurrency: int = 8


class ServerActionTestOut(BaseModel):
    reachable: bool
    latencyMs: int | None
    protocolVersion: str
    message: str


class ServerSyncOut(BaseModel):
    server: ServerOut
    syncedTools: int
    syncedResources: int
    syncedPrompts: int


class ToolOut(BaseModel):
    id: str
    name: str
    namespacedId: str
    serverId: str
    serverName: str
    namespace: str
    description: str
    operationType: OperationType
    riskLevel: RiskLevel
    requiresApproval: bool
    requiredPermissions: list[str]
    annotations: dict[str, Any]
    inputSchema: dict[str, Any]
    outputSchema: dict[str, Any] | None = None
    avgLatencyMs: int
    totalCalls24h: int
    successRate: float
    lastCalledAt: datetime | None = None
    tags: list[str]
    schemaDriftDetected: bool = False


class ResourceOut(BaseModel):
    id: str
    uri: str
    name: str
    description: str
    mimeType: str
    serverId: str
    serverName: str
    supportsSubscription: bool
    subscribed: bool
    sizeBytes: int | None = None
    updatedAt: datetime
    previewContent: str


class ResourceTemplateOut(BaseModel):
    id: str
    uriTemplate: str
    name: str
    description: str
    mimeType: str
    serverId: str
    serverName: str


class PromptArgumentOut(BaseModel):
    name: str
    description: str
    required: bool
    defaultValue: str | None = None


class PromptOut(BaseModel):
    id: str
    name: str
    description: str
    serverId: str
    serverName: str
    arguments: list[PromptArgumentOut]
    templatePreview: str


class PromptRenderRequest(BaseModel):
    arguments: dict[str, str] = Field(default_factory=dict)


class RegistryTemplateOut(BaseModel):
    id: str
    name: str
    slug: str
    category: str
    description: str
    supportedTransports: list[TransportType]
    defaultTransport: TransportType
    trustStatus: str
    installedInWorkspace: bool = False
    maintainer: str
    version: str
    requiredCredentials: list[str]
    prerequisites: list[str]
    sampleTools: list[str]
    defaultCommand: str | None = None
    defaultArgs: list[str] | None = None
    defaultEndpoint: str | None = None


class ProtocolMessageOut(BaseModel):
    id: str
    jsonrpc: str = "2.0"
    requestId: str
    direction: str
    method: str
    serverId: str
    serverName: str
    transport: TransportType
    protocolVersion: str
    durationMs: int
    statusCode: int
    timestamp: datetime
    isWriteOperation: bool
    requestPayload: dict[str, Any]
    responsePayload: dict[str, Any]
    errorObject: dict[str, Any] | None = None


class InspectorSendRequest(BaseModel):
    serverId: str
    method: str
    params: dict[str, Any] = Field(default_factory=dict)
    replayWriteAllowed: bool = False
    diagnosticMode: bool = False


class SemanticToolHitOut(BaseModel):
    tool: ToolOut
    score: float
    semanticScore: float
    lexicalScore: float
    policyEffect: str
    policyReason: str
    matchedTerms: list[str] = Field(default_factory=list)


class SemanticSearchOut(BaseModel):
    query: str
    mode: str
    latencyMs: int
    embeddingProvider: str
    candidateCount: int
    hits: list[SemanticToolHitOut]
