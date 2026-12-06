export type UserRole = 'administrator' | 'developer' | 'operator' | 'viewer';

export type PermissionAction =
  | 'servers:read'
  | 'servers:write'
  | 'servers:delete'
  | 'tools:read'
  | 'tools:execute_read'
  | 'tools:execute_write'
  | 'resources:read'
  | 'prompts:read'
  | 'workflows:read'
  | 'workflows:write'
  | 'approvals:read'
  | 'approvals:decide'
  | 'security:read'
  | 'security:write'
  | 'analytics:read'
  | 'audit:read'
  | 'settings:read'
  | 'settings:write';

export interface User {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  avatarUrl?: string;
  department: string;
  organization: string;
  workspace: string;
  mfaEnabled: boolean;
  lastLoginAt: string;
}

export interface AuthSession {
  user: User;
  accessToken: string;
  expiresAt: string;
  authMode?: 'oidc_jwt' | 'dev_auth';
}

export interface LoginPayload {
  email: string;
  password: string;
  role?: UserRole;
}

export interface RegisterPayload {
  name: string;
  email: string;
  password: string;
  inviteCode?: string;
  organization: string;
}

export interface GoogleOAuthServiceItem {
  serverId: string;
  name: string;
  namespace: string;
  description: string;
  scopes: string[];
}

export interface GoogleAvailableServicesResponse {
  configured: boolean;
  redirectUri: string;
  services: GoogleOAuthServiceItem[];
}

export interface GoogleOAuthStartResponse {
  authUrl: string;
  scopes: string[];
  redirectUri: string;
}

export interface GoogleOAuthCallbackResponse {
  session: AuthSession;
  connectedEmail: string;
  grantedScopes: string[];
  connectedServerIds: string[];
}

export interface GoogleServerConnectionState {
  serverId: string;
  name: string;
  namespace: string;
  connected: boolean;
  missingScopes: string[];
}

export interface GoogleConnectionStatus {
  configured: boolean;
  connected: boolean;
  email?: string | null;
  grantedScopes: string[];
  servers: GoogleServerConnectionState[];
}

export interface GoogleAdminConfig {
  configured: boolean;
  clientId: string;
  clientSecretPreview: string;
  projectId: string;
  redirectUri: string;
}

export interface GoogleAdminConfigUpdate {
  rawJson?: string;
  clientId?: string;
  clientSecret?: string;
  projectId?: string;
  redirectUri?: string;
}

export interface AtlassianOAuthStartResponse {
  authUrl: string;
  scopes: string[];
  redirectUri: string;
}

export interface AtlassianOAuthCallbackResponse {
  connectedEmail: string;
  displayName: string;
  siteUrl: string;
  siteName: string;
  grantedScopes: string[];
  connectedServerIds: string[];
}

export interface AtlassianConnectionStatus {
  configured: boolean;
  connected: boolean;
  email?: string | null;
  displayName?: string | null;
  siteUrl?: string | null;
  siteName?: string | null;
  grantedScopes: string[];
  servers: GoogleServerConnectionState[];
}

export interface AtlassianAdminConfig {
  configured: boolean;
  clientId: string;
  clientSecretPreview: string;
  redirectUri: string;
}

export interface AtlassianAdminConfigUpdate {
  clientId: string;
  clientSecret?: string;
  redirectUri?: string;
}
