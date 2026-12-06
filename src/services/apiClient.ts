import axios from 'axios';
import { env } from '@/lib/env';

export const apiClient = axios.create({
  baseURL: env.apiBaseUrl,
  timeout: 15_000,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  const token = sessionStorage.getItem('mcp_nexus_access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  const workspaceId = sessionStorage.getItem('mcp_nexus_workspace_id');
  if (workspaceId) {
    config.headers['X-Workspace-ID'] = workspaceId;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const message = error?.response?.data?.message || error?.response?.data?.detail || error?.message || 'Unexpected API error';
    return Promise.reject(new Error(message));
  },
);
