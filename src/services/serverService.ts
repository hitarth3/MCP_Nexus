import { apiClient } from './apiClient';
import {
  CreateServerPayload,
  DashboardMetrics,
  McpPrompt,
  McpResource,
  McpResourceTemplate,
  McpServer,
  McpTool,
  PaginatedResponse,
  ProtocolMessage,
  RegistryTemplate,
  SecurityEvent,
  TimeRange,
  ToolExecution,
  WorkflowDefinition,
} from '@/types';

export interface DashboardPayload {
  metrics: DashboardMetrics;
  servers: McpServer[];
  recentExecutions: ToolExecution[];
  activeWorkflows: WorkflowDefinition[];
  securityEvents: SecurityEvent[];
}

export interface ServerDetailsPayload {
  server: McpServer;
  tools: McpTool[];
  resources: McpResource[];
  prompts: McpPrompt[];
  protocolMessages: ProtocolMessage[];
  executions: ToolExecution[];
}

export const dashboardService = {
  async getOverview(range: TimeRange): Promise<DashboardPayload> {
    const { data } = await apiClient.get<DashboardPayload>('/dashboard', { params: { range } });
    return data;
  },
};

export const serverService = {
  async list(params?: { search?: string; status?: string; transport?: string; page?: number; pageSize?: number }) {
    const { data } = await apiClient.get<PaginatedResponse<McpServer>>('/servers', { params });
    return data;
  },
  async getDetails(serverId: string) {
    const { data } = await apiClient.get<ServerDetailsPayload>(`/servers/${serverId}`);
    return data;
  },
  async create(payload: CreateServerPayload) {
    const { data } = await apiClient.post<McpServer>('/servers', payload);
    return data;
  },
  async update(serverId: string, payload: Partial<McpServer>) {
    const { data } = await apiClient.patch<McpServer>(`/servers/${serverId}`, payload);
    return data;
  },
  async remove(serverId: string) {
    const { data } = await apiClient.delete<{ deleted: boolean }>(`/servers/${serverId}`);
    return data;
  },
  async connect(serverId: string) {
    const { data } = await apiClient.post<McpServer>(`/servers/${serverId}/connect`);
    return data;
  },
  async disconnect(serverId: string) {
    const { data } = await apiClient.post<McpServer>(`/servers/${serverId}/disconnect`);
    return data;
  },
  async reconnect(serverId: string) {
    const { data } = await apiClient.post<McpServer>(`/servers/${serverId}/reconnect`);
    return data;
  },
  async testConnection(serverId: string) {
    const { data } = await apiClient.post<{ reachable: boolean; latencyMs: number | null; protocolVersion: string; message: string }>(
      `/servers/${serverId}/test`,
    );
    return data;
  },
  async syncCapabilities(serverId: string) {
    const { data } = await apiClient.post<{ server: McpServer; syncedTools: number; syncedResources: number; syncedPrompts: number }>(
      `/servers/${serverId}/sync`,
    );
    return data;
  },
  async toggleDisable(serverId: string) {
    const { data } = await apiClient.post<McpServer>(`/servers/${serverId}/toggle-disable`);
    return data;
  },
};

export const registryService = {
  async listTemplates(params?: { search?: string; category?: string; transport?: string }) {
    const { data } = await apiClient.get<RegistryTemplate[]>('/registry', { params });
    return data;
  },
};

export const resourceService = {
  async list() {
    const { data } = await apiClient.get<{ resources: McpResource[]; templates: McpResourceTemplate[] }>('/resources');
    return data;
  },
  async read(resourceId: string) {
    const { data } = await apiClient.post<{ uri: string; mimeType: string; content: string; readAt: string }>(
      `/resources/${resourceId}/read`,
    );
    return data;
  },
  async toggleSubscribe(resourceId: string) {
    const { data } = await apiClient.post<McpResource>(`/resources/${resourceId}/toggle-subscribe`);
    return data;
  },
};

export const promptService = {
  async list() {
    const { data } = await apiClient.get<McpPrompt[]>('/prompts');
    return data;
  },
  async render(promptId: string, args: Record<string, string>) {
    const { data } = await apiClient.post<{ promptName: string; rendered: string; generatedAt: string }>(
      `/prompts/${promptId}/render`,
      { arguments: args },
    );
    return data;
  },
};
