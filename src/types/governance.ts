import { OperationType, RiskLevel } from './common';
import { UserRole } from './auth';

export type ExecutionStatus = 'success' | 'error' | 'pending_approval' | 'cancelled' | 'timeout';

export interface ToolExecution {
  id: string;
  requestId: string;
  correlationId: string;
  userId: string;
  userName: string;
  serverId: string;
  serverName: string;
  toolId: string;
  toolName: string;
  operationType: OperationType;
  riskLevel: RiskLevel;
  status: ExecutionStatus;
  durationMs: number | null;
  timestamp: string;
  sanitizedInput: Record<string, unknown>;
  sanitizedOutput?: Record<string, unknown>;
  errorMessage?: string;
  source: 'playground' | 'workflow' | 'assistant' | 'inspector' | 'api';
}

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'expired';

export interface ApprovalRequest {
  id: string;
  correlationId: string;
  requestedBy: string;
  requestedByRole: UserRole;
  serverId: string;
  serverName: string;
  toolId: string;
  toolName: string;
  proposedAction: string;
  arguments: Record<string, unknown>;
  riskLevel: RiskLevel;
  affectedResources: string[];
  status: ApprovalStatus;
  createdAt: string;
  expiresAt: string;
  decidedBy?: string;
  decidedAt?: string;
  decisionReason?: string;
  source: 'playground' | 'workflow' | 'assistant';
}

export interface AccessPolicy {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  effect: 'allow' | 'deny' | 'require_approval';
  priority: number;
  conditions: {
    serverPattern: string;
    toolPattern: string;
    roles: UserRole[];
    operationTypes: OperationType[];
    riskLevels: RiskLevel[];
  };
  updatedAt: string;
  updatedBy: string;
}

export interface SecurityEvent {
  id: string;
  type:
    | 'blocked_request'
    | 'prompt_injection_warning'
    | 'privilege_escalation_attempt'
    | 'credential_access_denied'
    | 'approval_bypass_blocked'
    | 'untrusted_server_alert';
  severity: RiskLevel;
  title: string;
  description: string;
  actor: string;
  serverName: string;
  toolName?: string;
  timestamp: string;
  correlationId: string;
  actionTaken: string;
  metadata: Record<string, unknown>;
}

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  actor: string;
  actorRole: UserRole;
  action: string;
  resourceType: 'server' | 'tool' | 'workflow' | 'policy' | 'approval' | 'auth' | 'settings';
  resourceName: string;
  outcome: 'success' | 'failure' | 'denied';
  correlationId: string;
  ipAddress: string;
  details: Record<string, unknown>;
}

export interface DashboardMetrics {
  totalServers: number;
  healthyServers: number;
  degradedServers: number;
  disconnectedServers: number;
  discoveredTools: number;
  totalExecutions: number;
  successRatePercent: number;
  avgLatencyMs: number;
  pendingApprovals: number;
  securityAlerts: number;
  executionTrends: Array<{
    bucket: string;
    success: number;
    error: number;
    blocked: number;
    avgLatencyMs: number;
  }>;
  latencySeries: Array<{
    bucket: string;
    p50: number;
    p95: number;
    p99: number;
  }>;
  toolUsageByServer: Array<{
    serverName: string;
    calls: number;
    errors: number;
  }>;
}

export interface AnalyticsOverview {
  throughputSeries: Array<{
    bucket: string;
    requestsPerMin: number;
    errorsPerMin: number;
  }>;
  latencyByServer: Array<{
    serverName: string;
    p50: number;
    p95: number;
    p99: number;
  }>;
  errorRateTrend: Array<{
    bucket: string;
    errorRate: number;
  }>;
  toolPopularity: Array<{
    toolName: string;
    serverName: string;
    calls: number;
    avgLatencyMs: number;
  }>;
  serverAvailability: Array<{
    serverName: string;
    uptimePercent: number;
    incidents: number;
  }>;
  aiTokenUsage: Array<{
    bucket: string;
    promptTokens: number;
    completionTokens: number;
    estimatedCostUsd: number;
  }>;
  isDemoMetrics?: boolean;
}

export interface TeamMember {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  status: 'active' | 'invited';
  mfaEnabled: boolean;
  lastActive: string;
}

export interface ModelProvider {
  id: string;
  name: string;
  provider: string;
  providerType?: 'openai_compatible' | 'ollama' | 'deterministic';
  baseUrl?: string;
  modelId: string;
  status: 'configured' | 'unconfigured' | 'disabled';
  credentialRef?: string;
  hasApiKey?: boolean;
  apiKeyPreview?: string | null;
  defaultForAssistant: boolean;
  enabled?: boolean;
  timeoutSeconds?: number;
}

export interface ApiClientEntry {
  id: string;
  name: string;
  clientId: string;
  scopes: string[];
  lastUsed: string;
  status: 'active' | 'revoked';
}

export interface CredentialEntry {
  id: string;
  ref: string;
  label: string;
  type: 'bearer' | 'api_key' | 'db_uri' | 'mtls';
  maskedPreview: string;
  boundServers: string[];
  rotatedAt: string;
}
