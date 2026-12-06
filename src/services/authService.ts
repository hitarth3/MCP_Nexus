import { apiClient } from './apiClient';
import {
  AtlassianAdminConfig,
  AtlassianAdminConfigUpdate,
  AtlassianConnectionStatus,
  AtlassianOAuthCallbackResponse,
  AtlassianOAuthStartResponse,
  AuthSession,
  GoogleAdminConfig,
  GoogleAdminConfigUpdate,
  GoogleAvailableServicesResponse,
  GoogleConnectionStatus,
  GoogleOAuthCallbackResponse,
  GoogleOAuthStartResponse,
  LoginPayload,
  RegisterPayload,
  User,
} from '@/types';
import { OpenApiAuthConfig } from '@/types/openapi';

export const authService = {
  async getConfig(): Promise<OpenApiAuthConfig> {
    const { data } = await apiClient.get<OpenApiAuthConfig>('/auth/config');
    return data;
  },

  async login(payload: LoginPayload): Promise<AuthSession> {
    const { data } = await apiClient.post<{
      user: User & { workspaceId?: string };
      accessToken: string;
      expiresAt: string;
      authMode: 'oidc_jwt' | 'dev_auth';
    }>('/auth/dev-token', {
      email: payload.email,
      role: payload.role ?? 'administrator',
    });
    return {
      user: data.user,
      accessToken: data.accessToken,
      expiresAt: data.expiresAt,
      authMode: data.authMode,
    };
  },

  async exchangePkceCode(code: string, codeVerifier: string, redirectUri: string): Promise<AuthSession> {
    const { data } = await apiClient.post<{
      user: User;
      accessToken: string;
      expiresAt: string;
    }>('/auth/pkce/exchange', { code, codeVerifier, redirectUri });
    return {
      user: data.user,
      accessToken: data.accessToken,
      expiresAt: data.expiresAt,
      authMode: 'oidc_jwt',
    };
  },

  async register(payload: RegisterPayload): Promise<AuthSession> {
    const { data } = await apiClient.post<AuthSession>('/auth/register', payload);
    return data;
  },

  async getGoogleAvailableServices(): Promise<GoogleAvailableServicesResponse> {
    const { data } = await apiClient.get<GoogleAvailableServicesResponse>('/auth/google/available-services');
    return data;
  },

  async startGoogleOAuth(payload?: {
    serverIds?: string[];
    redirectUri?: string;
  }): Promise<GoogleOAuthStartResponse> {
    const { data } = await apiClient.post<GoogleOAuthStartResponse>('/auth/google/start', {
      serverIds: payload?.serverIds,
      redirectUri: payload?.redirectUri ?? `${window.location.origin}/auth/google/callback`,
    });
    return data;
  },

  async completeGoogleOAuth(
    code: string,
    state: string,
    redirectUri?: string,
  ): Promise<GoogleOAuthCallbackResponse> {
    const { data } = await apiClient.post<GoogleOAuthCallbackResponse>('/auth/google/callback', {
      code,
      state,
      redirectUri: redirectUri ?? `${window.location.origin}/auth/google/callback`,
    });
    return data;
  },

  async getGoogleStatus(): Promise<GoogleConnectionStatus> {
    const { data } = await apiClient.get<GoogleConnectionStatus>('/auth/google/status');
    return data;
  },

  async disconnectGoogle(): Promise<void> {
    await apiClient.delete('/auth/google/disconnect');
  },

  async getGoogleAdminConfig(): Promise<GoogleAdminConfig> {
    const { data } = await apiClient.get<GoogleAdminConfig>('/auth/google/admin-config');
    return data;
  },

  async updateGoogleAdminConfig(payload: GoogleAdminConfigUpdate): Promise<GoogleAdminConfig> {
    const { data } = await apiClient.put<GoogleAdminConfig>('/auth/google/admin-config', payload);
    return data;
  },

  async startAtlassianOAuth(payload?: {
    serverIds?: string[];
    redirectUri?: string;
  }): Promise<AtlassianOAuthStartResponse> {
    const { data } = await apiClient.post<AtlassianOAuthStartResponse>('/auth/atlassian/start', {
      serverIds: payload?.serverIds,
      redirectUri: payload?.redirectUri ?? `${window.location.origin}/auth/atlassian/callback`,
    });
    return data;
  },

  async completeAtlassianOAuth(
    code: string,
    state: string,
    redirectUri?: string,
  ): Promise<AtlassianOAuthCallbackResponse> {
    const { data } = await apiClient.post<AtlassianOAuthCallbackResponse>('/auth/atlassian/callback', {
      code,
      state,
      redirectUri: redirectUri ?? `${window.location.origin}/auth/atlassian/callback`,
    });
    return data;
  },

  async getAtlassianStatus(): Promise<AtlassianConnectionStatus> {
    const { data } = await apiClient.get<AtlassianConnectionStatus>('/auth/atlassian/status');
    return data;
  },

  async disconnectAtlassian(): Promise<void> {
    await apiClient.delete('/auth/atlassian/disconnect');
  },

  async getAtlassianAdminConfig(): Promise<AtlassianAdminConfig> {
    const { data } = await apiClient.get<AtlassianAdminConfig>('/auth/atlassian/admin-config');
    return data;
  },

  async updateAtlassianAdminConfig(payload: AtlassianAdminConfigUpdate): Promise<AtlassianAdminConfig> {
    const { data } = await apiClient.put<AtlassianAdminConfig>('/auth/atlassian/admin-config', payload);
    return data;
  },
};
