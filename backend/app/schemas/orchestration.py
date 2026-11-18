from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.auth import ApiClientOut


class WorkflowSaveRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=2, max_length=160)
    description: str = ""
    status: str = "draft"
    version: str = "0.1.0"
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)


class WorkflowOut(BaseModel):
    id: str
    name: str
    description: str
    status: str
    version: str
    updatedAt: datetime
    updatedBy: str
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]


class WorkflowRunStepOut(BaseModel):
    nodeId: str
    nodeLabel: str
    kind: str
    status: str
    durationMs: int
    outputSummary: str
    executionId: str | None = None
    approvalId: str | None = None
    outputJson: dict[str, Any] = Field(default_factory=dict)
    attempt: int = 1
    errorMessage: str | None = None


class WorkflowRunOut(BaseModel):
    id: str
    workflowId: str
    workflowName: str
    version: str = "0.1.0"
    status: str
    startedAt: datetime
    durationMs: int
    triggeredBy: str
    pendingApprovalId: str | None = None
    output: dict[str, Any] = Field(default_factory=dict)
    correlationId: str = ""
    errorMessage: str | None = None
    steps: list[WorkflowRunStepOut]


class WorkflowValidateRequest(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)


class WorkflowValidateOut(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    levels: list[list[str]] = Field(default_factory=list)


class WorkflowRunRequest(BaseModel):
    triggerInput: dict[str, Any] = Field(default_factory=dict)
    maxConcurrency: int | None = Field(default=None, ge=1, le=16)


class AssistantMessageRequest(BaseModel):
    conversationId: str | None = None
    prompt: str = Field(min_length=1, max_length=4000)
    mode: str = "supervised_write"
    selectedServerIds: list[str] = Field(default_factory=list)
    providerId: str | None = None


class AgentRunOut(BaseModel):
    id: str
    conversationId: str
    status: str
    taskPrompt: str
    modelProvider: str
    stages: list[dict[str, Any]]
    retrievalTrace: list[dict[str, Any]]
    plan: dict[str, Any]
    pendingApprovalId: str | None = None
    tokenUsage: int
    latencyMs: int
    correlationId: str
    createdAt: datetime


class ModelProviderCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    providerType: str = Field(pattern=r"^(openai_compatible|ollama)$")
    baseUrl: str = Field(min_length=8, max_length=255)
    defaultModel: str = Field(min_length=1, max_length=120)
    apiKey: str | None = Field(default=None, max_length=2048)
    enabled: bool = True
    isDefault: bool = False
    timeoutSeconds: int = Field(default=45, ge=5, le=300)


class ModelProviderOut(BaseModel):
    id: str
    name: str
    provider: str
    providerType: str
    baseUrl: str
    modelId: str
    status: str
    hasApiKey: bool
    apiKeyPreview: str | None = None
    defaultForAssistant: bool
    enabled: bool
    timeoutSeconds: int


class ConversationOut(BaseModel):
    id: str
    title: str
    updatedAt: datetime
    mode: str
    selectedServerIds: list[str]
    messages: list[dict[str, Any]]


class NotificationOut(BaseModel):
    id: str
    title: str
    message: str
    severity: str
    timestamp: datetime
    read: bool
    link: str | None = None


class CredentialCreate(BaseModel):
    referenceUri: str = Field(min_length=4, max_length=200)
    label: str = Field(min_length=2, max_length=150)
    credentialType: str = "bearer"
    secretValue: str = Field(min_length=1, max_length=2048)
    serverId: str | None = None


class CredentialOut(BaseModel):
    id: str
    ref: str
    label: str
    type: str
    maskedPreview: str
    boundServers: list[str]
    rotatedAt: str


class SettingsPayloadOut(BaseModel):
    teamMembers: list[dict[str, Any]]
    modelProviders: list[dict[str, Any]]
    apiClients: list[ApiClientOut]
    credentials: list[CredentialOut]
    workspaceSettings: dict[str, Any]
