import { OperationType, RiskLevel } from './common';

export type TransportType = 'stdio' | 'streamable_http';
export type ServerStatus = 'healthy' | 'degraded' | 'disconnected' | 'connecting' | 'disabled';
export type HttpAuthType = 'none' | 'bearer' | 'api_key' | 'oauth2_client' | 'mtls';

export interface StdioServerConfig {
  command: string;
  args: string[];
  envRefs: Record<string, string>;
  cwd?: string;
}

export interface HttpServerConfig {
  endpointUrl: string;
  authType: HttpAuthType;
  credentialRef?: string;
  timeoutMs: number;
  headers?: Record<string, string>;
}

export interface ServerAuthConfig {
  mode: 'server_credentials' | 'per_user_oauth';
  provider?: 'google' | 'atlassian' | null;
  scopes: string[];
}

export interface ServerCapabilities {
  tools?: { listChanged?: boolean };
  resources?: { subscribe?: boolean; listChanged?: boolean };
  prompts?: { listChanged?: boolean };
  logging?: Record<string, unknown>;
  experimental?: Record<string, unknown>;
}

export interface McpServer {
  id: string;
  name: string;
  namespace: string;
  description: string;
  transport: TransportType;
  status: ServerStatus;
  enabled: boolean;
  protocolVersion: string;
  supportsLifecycleInit: boolean;
  trustLevel: 'verified' | 'internal' | 'community' | 'untrusted';
  toolCount: number;
  resourceCount: number;
  promptCount: number;
  latencyMs: number | null;
  uptimePercent: number;
  lastHealthCheck: string;
  lastSyncedAt: string;
  tags: string[];
  ownerTeam: string;
  stdioConfig?: StdioServerConfig;
  httpConfig?: HttpServerConfig;
  authConfig?: ServerAuthConfig | null;
  capabilities: ServerCapabilities;
  latencyHistory: Array<{ time: string; latencyMs: number; errorRate: number }>;
  connectionPhase?: string;
  circuitState?: string;
  replicaGroup?: string | null;
}

export interface CreateServerPayload {
  name: string;
  namespace: string;
  description: string;
  transport: TransportType;
  protocolVersion: string;
  ownerTeam: string;
  tags: string[];
  stdioConfig?: StdioServerConfig;
  httpConfig?: HttpServerConfig;
  authConfig?: ServerAuthConfig | null;
}

export interface JsonSchemaProperty {
  type?: string;
  description?: string;
  default?: unknown;
  enum?: string[];
  minimum?: number;
  maximum?: number;
  items?: JsonSchemaProperty;
  properties?: Record<string, JsonSchemaProperty>;
  required?: string[];
}

export interface JsonSchema {
  type: 'object';
  properties: Record<string, JsonSchemaProperty>;
  required?: string[];
  additionalProperties?: boolean;
}

export interface ToolAnnotations {
  readOnlyHint?: boolean;
  destructiveHint?: boolean;
  idempotentHint?: boolean;
  openWorldHint?: boolean;
  requiresApproval?: boolean;
}

export interface McpTool {
  id: string;
  name: string;
  namespacedId: string;
  serverId: string;
  serverName: string;
  namespace: string;
  description: string;
  operationType: OperationType;
  riskLevel: RiskLevel;
  requiresApproval: boolean;
  requiredPermissions: string[];
  annotations: ToolAnnotations;
  inputSchema: JsonSchema;
  outputSchema?: JsonSchema;
  avgLatencyMs: number;
  totalCalls24h: number;
  successRate: number;
  lastCalledAt: string;
  tags: string[];
  schemaDriftDetected?: boolean;
}

export interface McpResource {
  id: string;
  uri: string;
  name: string;
  description: string;
  mimeType: string;
  serverId: string;
  serverName: string;
  supportsSubscription: boolean;
  subscribed: boolean;
  sizeBytes?: number;
  updatedAt: string;
  previewContent: string;
}

export interface McpResourceTemplate {
  id: string;
  uriTemplate: string;
  name: string;
  description: string;
  mimeType: string;
  serverId: string;
  serverName: string;
}

export interface McpPromptArgument {
  name: string;
  description: string;
  required: boolean;
  defaultValue?: string;
}

export interface McpPrompt {
  id: string;
  name: string;
  description: string;
  serverId: string;
  serverName: string;
  arguments: McpPromptArgument[];
  templatePreview: string;
}

export interface RegistryTemplate {
  id: string;
  name: string;
  slug: string;
  category:
    | 'Database'
    | 'Developer Tools'
    | 'Filesystem'
    | 'API & Integration'
    | 'Infrastructure'
    | 'Observability'
    | 'Analytics'
    | 'Documents';
  description: string;
  supportedTransports: TransportType[];
  defaultTransport: TransportType;
  trustStatus: 'verified' | 'curated_template' | 'community_template' | 'custom_template';
  installedInWorkspace?: boolean;
  maintainer: string;
  version: string;
  requiredCredentials: string[];
  prerequisites: string[];
  sampleTools: string[];
  defaultCommand?: string;
  defaultArgs?: string[];
  defaultEndpoint?: string;
}

export interface ProtocolMessage {
  id: string;
  jsonrpc: '2.0';
  requestId: string | number;
  direction: 'outbound' | 'inbound';
  method: string;
  serverId: string;
  serverName: string;
  transport: TransportType;
  protocolVersion: string;
  durationMs: number;
  statusCode: number;
  timestamp: string;
  isWriteOperation: boolean;
  requestPayload: Record<string, unknown>;
  responsePayload: Record<string, unknown>;
  errorObject?: {
    code: number;
    message: string;
    data?: unknown;
  };
}

export interface SemanticToolHit {
  tool: McpTool;
  score: number;
  semanticScore: number;
  lexicalScore: number;
  policyEffect: string;
  policyReason: string;
  matchedTerms: string[];
}

export interface SemanticSearchResponse {
  query: string;
  mode: string;
  latencyMs: number;
  embeddingProvider: string;
  candidateCount: number;
  hits: SemanticToolHit[];
}
