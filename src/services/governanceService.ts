import { apiClient } from './apiClient';
import {
  AccessPolicy,
  AnalyticsOverview,
  ApiClientEntry,
  ApprovalRequest,
  AuditLogEntry,
  CredentialEntry,
  ModelProvider,
  OperationType,
  PaginatedResponse,
  RiskLevel,
  SecurityEvent,
  TeamMember,
  ToolExecution,
  UserRole,
} from '@/types';

export const executionService = {
  async list(params?: { search?: string; status?: string; page?: number; pageSize?: number }) {
    const { data } = await apiClient.get<PaginatedResponse<ToolExecution>>('/executions', { params });
    return data;
  },
  async submitJob(payload: {
    serverId: string;
    toolId: string;
    arguments: Record<string, unknown>;
    source?: string;
    idempotencyKey?: string;
    timeoutMs?: number;
  }) {
    const { data } = await apiClient.post('/executions', payload);
    return data;
  },
  async cancel(executionId: string) {
    const { data } = await apiClient.post<ToolExecution>(`/executions/${executionId}/cancel`);
    return data;
  },
  async getEvents(executionId: string) {
    const { data } = await apiClient.get(`/executions/${executionId}/events`);
    return data;
  },
};

export const approvalService = {
  async list(status?: string) {
    const { data } = await apiClient.get<ApprovalRequest[]>('/approvals', { params: { status } });
    return data;
  },
  async decide(approvalId: string, decision: 'approve' | 'reject', payload: { decidedBy: string; reason: string }) {
    const { data } = await apiClient.post<ApprovalRequest>(`/approvals/${approvalId}/${decision}`, payload);
    return data;
  },
};

export const securityService = {
  async getOverview() {
    const { data } = await apiClient.get<{ policies: AccessPolicy[]; events: SecurityEvent[] }>('/security');
    return data;
  },
  async createPolicy(payload: Omit<AccessPolicy, 'id' | 'updatedAt' | 'updatedBy'>) {
    const { data } = await apiClient.post<AccessPolicy>('/security/policies', payload);
    return data;
  },
  async togglePolicy(policyId: string) {
    const { data } = await apiClient.post<AccessPolicy>(`/security/policies/${policyId}/toggle`);
    return data;
  },
  async simulate(payload: { role: UserRole; operationType: OperationType; riskLevel: RiskLevel }) {
    const { data } = await apiClient.post<{ decision: string; matchedPolicy: AccessPolicy | null }>(
      '/security/simulate',
      payload,
    );
    return data;
  },
};

export const analyticsService = {
  async getOverview() {
    const { data } = await apiClient.get<AnalyticsOverview>('/analytics');
    return data;
  },
};

export const auditService = {
  async list(params?: { search?: string; outcome?: string; resourceType?: string; page?: number; pageSize?: number }) {
    const { data } = await apiClient.get<PaginatedResponse<AuditLogEntry>>('/audit-logs', { params });
    return data;
  },
};

export const settingsService = {
  async upsertModelProvider(payload: {
    name: string;
    providerType: 'openai_compatible' | 'ollama';
    baseUrl: string;
    defaultModel: string;
    apiKey?: string;
    enabled?: boolean;
    isDefault?: boolean;
    timeoutSeconds?: number;
  }) {
    const { data } = await apiClient.post<ModelProvider>('/settings/model-providers', payload);
    return data;
  },
  async deleteModelProvider(providerId: string) {
    const { data } = await apiClient.delete<{ deleted: boolean }>(`/settings/model-providers/${providerId}`);
    return data;
  },
  async getAll() {
    const { data } = await apiClient.get<{
      teamMembers: TeamMember[];
      modelProviders: ModelProvider[];
      apiClients: ApiClientEntry[];
      credentials: CredentialEntry[];
    }>('/settings');
    return data;
  },
};
