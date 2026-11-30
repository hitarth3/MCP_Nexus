from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field


class PlannedStep(BaseModel):
    step_id: str
    goal: str
    intent_query: str
    preferred_operation: Literal["read", "write", "destructive"] = "read"
    depends_on: list[str] = Field(default_factory=list)
    expected_outcome: str = ""


class AgentPlan(BaseModel):
    summary: str
    steps: list[PlannedStep] = Field(default_factory=list)
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    selected_domains: list[str] = Field(default_factory=list)


class PrincipalSnapshot(TypedDict):
    user_id: str | None
    email: str
    name: str
    role: str
    organization_id: str
    workspace_id: str
    permissions: list[str]
    client_ip: str


class AgentGraphState(TypedDict, total=False):
    agent_run_id: str
    workspace_id: str
    conversation_id: str
    thread_id: str
    correlation_id: str
    task: str
    mode: str  # read_only | supervised_write | dry_run
    selected_server_ids: list[str]
    provider_name: str
    principal: PrincipalSnapshot

    # Control & Guardrail tracking
    next_node: str
    iteration: int
    tool_call_count: int
    token_usage: int
    started_epoch: float
    error_message: str | None

    # Artifacts across graph nodes
    plan: dict[str, Any]
    discovered_tools: list[dict[str, Any]]
    retrieval_trace: list[dict[str, Any]]
    validated_actions: list[dict[str, Any]]
    current_step_index: int
    execution_results: list[dict[str, Any]]
    pending_approval_id: str | None
    recovery_advice: list[str]
    evaluation: dict[str, Any]
    stages: list[dict[str, Any]]
    final_response: str
    status: str  # running | awaiting_approval | completed | failed | stopped_budget
