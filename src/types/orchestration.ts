export type WorkflowNodeKind =
  | 'trigger'
  | 'mcp_tool'
  | 'resource_reader'
  | 'prompt'
  | 'condition'
  | 'ai_agent'
  | 'parallel'
  | 'approval'
  | 'transform'
  | 'output';

export interface WorkflowNodeData extends Record<string, unknown> {
  label: string;
  kind: WorkflowNodeKind;
  description?: string;
  serverId?: string;
  toolId?: string;
  toolName?: string;
  resourceUri?: string;
  conditionExpr?: string;
  agentModel?: string;
  agentPrompt?: string;
  approvalRole?: string;
  transformScript?: string;
  configJson?: string;
}

export interface WorkflowEdgeData {
  id: string;
  source: string;
  target: string;
  label?: string;
}

export interface WorkflowNodeRecord {
  id: string;
  type: string;
  position: { x: number; y: number };
  data: WorkflowNodeData;
}

export interface WorkflowDefinition {
  id: string;
  name: string;
  description: string;
  status: 'draft' | 'published' | 'archived';
  version: string;
  updatedAt: string;
  updatedBy: string;
  nodes: WorkflowNodeRecord[];
  edges: WorkflowEdgeData[];
}

export interface WorkflowRunStep {
  nodeId: string;
  nodeLabel: string;
  kind: WorkflowNodeKind;
  status: 'completed' | 'running' | 'pending_approval' | 'failed';
  durationMs: number;
  outputSummary: string;
  executionId?: string | null;
  approvalId?: string | null;
  outputJson?: Record<string, unknown>;
  attempt?: number;
  errorMessage?: string | null;
}

export interface WorkflowRun {
  id: string;
  workflowId: string;
  workflowName: string;
  version?: string;
  status: 'completed' | 'running' | 'awaiting_approval' | 'failed' | 'cancelled';
  startedAt: string;
  durationMs: number;
  triggeredBy: string;
  pendingApprovalId?: string | null;
  output?: Record<string, unknown>;
  correlationId?: string;
  errorMessage?: string | null;
  steps: WorkflowRunStep[];
}

export interface WorkflowValidationResponse {
  valid: boolean;
  errors: string[];
  warnings: string[];
  levels: string[][];
}

export interface AgentRunSummary {
  id: string;
  conversationId: string;
  status: string;
  taskPrompt: string;
  modelProvider: string;
  stages: Array<Record<string, unknown>>;
  retrievalTrace: Array<Record<string, unknown>>;
  plan: Record<string, unknown>;
  pendingApprovalId?: string | null;
  tokenUsage: number;
  latencyMs: number;
  correlationId: string;
  createdAt: string;
}

export type AssistantExecutionMode = 'plan_only' | 'read_only_auto' | 'supervised_write';

export interface AssistantStageEvent {
  stage: 'Planning' | 'Discovery' | 'Validation' | 'Execution' | 'Evaluation' | 'Recovery' | 'Supervisor';
  agent?: string;
  status: 'completed' | 'active' | 'pending' | 'blocked' | 'awaiting_approval' | 'warning' | 'failed';
  summary: string;
  durationMs?: number;
}

export interface AssistantMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  agentRunId?: string;
  modelProvider?: string;
  tokenUsage?: number;
  latencyMs?: number;
  plan?: string[];
  selectedTools?: Array<
    | string
    | {
        serverName: string;
        toolName: string;
        operationType: 'read' | 'write' | 'destructive';
        status: 'completed' | 'awaiting_approval' | 'blocked';
      }
  >;
  retrievalTrace?: Array<{
    stepId?: string;
    query?: string;
    mode?: string;
    latencyMs?: number;
    candidates?: Array<{
      namespacedId: string;
      serverName: string;
      score: number;
      semanticScore: number;
      lexicalScore: number;
      policyEffect: string;
    }>;
  }>;
  executionResults?: Array<{
    step_id?: string;
    execution_id?: string | null;
    approval_id?: string | null;
    status: string;
    server_name: string;
    tool_name: string;
    output?: unknown;
    output_summary?: string;
    error?: string | null;
    duration_ms?: number;
  }>;
  pendingApprovalId?: string | null;
  stages?: AssistantStageEvent[];
  structuredResults?: Array<{
    title: string;
    data: Record<string, unknown>;
  }>;
  approvalRequired?: {
    approvalId: string;
    actionSummary: string;
    riskLevel: string;
  };
  decisionSummary?: string;
}

export interface AssistantConversation {
  id: string;
  title: string;
  updatedAt: string;
  mode: AssistantExecutionMode;
  selectedServerIds: string[];
  messages: AssistantMessage[];
}
