export const env = {
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1',
  wsBaseUrl:
    import.meta.env.VITE_WS_BASE_URL ||
    (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/^http/, 'ws'),
  keycloakUrl: import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8080',
  keycloakRealm: import.meta.env.VITE_KEYCLOAK_REALM || 'mcp-nexus',
  keycloakClientId: import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'mcp-nexus-frontend',
  appEnv: import.meta.env.VITE_APP_ENV || 'development',
} as const;
