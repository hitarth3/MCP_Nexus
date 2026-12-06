import { apiClient } from './apiClient';
import {
  AgentRunSummary,
  AssistantConversation,
  AssistantExecutionMode,
  WorkflowDefinition,
  WorkflowRun,
  WorkflowValidationResponse,
} from '@/types';

export const workflowService = {
  async list() {
    const { data } = await apiClient.get<{ workflows: WorkflowDefinition[]; runs: WorkflowRun[] }>('/workflows');
    return data;
  },
  async save(workflow: WorkflowDefinition) {
    const { data } = await apiClient.post<WorkflowDefinition>('/workflows', workflow);
    return data;
  },
  async validate(nodes: unknown[], edges: unknown[]) {
    const { data } = await apiClient.post<WorkflowValidationResponse>('/workflows/validate', { nodes, edges });
    return data;
  },
  async getExamples() {
    const { data } = await apiClient.get<WorkflowDefinition[]>('/workflows/examples');
    return data;
  },
  async run(workflowId: string, triggerInput: Record<string, unknown> = {}) {
    const { data } = await apiClient.post<WorkflowRun>(`/workflows/${workflowId}/run`, { triggerInput });
    return data;
  },
  async cancelRun(runId: string) {
    const { data } = await apiClient.post<WorkflowRun>(`/workflows/runs/${runId}/cancel`);
    return data;
  },
};

export const assistantService = {
  async listConversations() {
    const { data } = await apiClient.get<AssistantConversation[]>('/assistant/conversations');
    return data;
  },
  async listRuns() {
    const { data } = await apiClient.get<AgentRunSummary[]>('/assistant/runs');
    return data;
  },
  async sendMessage(payload: {
    conversationId?: string;
    prompt: string;
    mode: AssistantExecutionMode;
    selectedServerIds: string[];
    providerId?: string;
  }) {
    const { data } = await apiClient.post<AssistantConversation>('/assistant/message', payload);
    return data;
  },
};
