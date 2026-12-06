import { apiClient } from './apiClient';
import { ApprovalRequest, McpTool, ProtocolMessage, SemanticSearchResponse, ToolExecution, UserRole } from '@/types';

export const toolService = {
  async list(params?: { search?: string; serverId?: string; riskLevel?: string; operationType?: string; sortBy?: string }) {
    const { data } = await apiClient.get<McpTool[]>('/tools', { params });
    return data;
  },
  async semanticSearch(params: {
    query: string;
    mode?: 'hybrid' | 'semantic' | 'keyword';
    topK?: number;
    serverId?: string;
    riskLevel?: string;
    operationType?: string;
  }) {
    const { data } = await apiClient.get<SemanticSearchResponse>('/tools/semantic-search', { params });
    return data;
  },
  async execute(payload: {
    serverId: string;
    toolId: string;
    arguments: Record<string, unknown>;
    source: ToolExecution['source'];
    actorName?: string;
    actorRole?: UserRole;
  }) {
    const { data } = await apiClient.post<{
      execution: ToolExecution;
      approvalCreated?: ApprovalRequest;
      blocked?: boolean;
    }>('/tools/execute', payload);
    return data;
  },
};

export const inspectorService = {
  async listMessages() {
    const { data } = await apiClient.get<ProtocolMessage[]>('/inspector/messages');
    return data;
  },
  async sendRequest(payload: {
    serverId: string;
    method: string;
    params: Record<string, unknown>;
    replayWriteAllowed?: boolean;
    diagnosticMode?: boolean;
  }) {
    const { data } = await apiClient.post<ProtocolMessage>('/inspector/send', payload);
    return data;
  },
};
