/**
 * TypeScript contract types aligned with FastAPI /api/v1/openapi.json (Phase 2).
 */
export interface OpenApiAuthConfig {
  mode: 'dev_auth_enabled' | 'keycloak_oidc';
  keycloakEnabled: boolean;
  devAuthEnabled: boolean;
  issuer: string;
  authUrl: string;
  tokenUrl: string;
  clientId: string;
  audience: string;
}

export interface OpenApiProblemError {
  code: string;
  message: string;
  correlation_id: string;
  details?: Record<string, unknown>;
}

export interface OpenApiExecutionEvent {
  id: string;
  executionId: string;
  fromStatus: string | null;
  toStatus: string;
  message: string;
  occurredAt: string;
}

export interface OpenApiRealtimeEvent {
  id: string;
  workspaceId: string;
  type:
    | 'connection.established'
    | 'server.updated'
    | 'execution.updated'
    | 'approval.created'
    | 'approval.decided'
    | 'workflow.run_updated'
    | 'security.alert';
  payload: Record<string, unknown>;
  correlationId?: string;
  timestamp: string;
}
