import { create } from 'zustand';
import { AuthSession, User } from '@/types';

interface AuthState {
  session: AuthSession | null;
  isAuthenticated: boolean;
  setSession: (session: AuthSession) => void;
  logout: () => void;
}

const loadPersistedSession = (): AuthSession | null => {
  const saved = sessionStorage.getItem('mcp_nexus_session');
  if (!saved) return null;
  try {
    return JSON.parse(saved) as AuthSession;
  } catch {
    return null;
  }
};

const initialSession = loadPersistedSession();

export const useAuthStore = create<AuthState>((set) => ({
  session: initialSession,
  isAuthenticated: Boolean(initialSession),
  setSession: (session) => {
    sessionStorage.setItem('mcp_nexus_access_token', session.accessToken);
    sessionStorage.setItem('mcp_nexus_session', JSON.stringify(session));
    const wsId = (session.user as User & { workspaceId?: string }).workspaceId;
    if (wsId) {
      sessionStorage.setItem('mcp_nexus_workspace_id', wsId);
    }
    set({ session, isAuthenticated: true });
  },
  logout: () => {
    sessionStorage.removeItem('mcp_nexus_access_token');
    sessionStorage.removeItem('mcp_nexus_session');
    sessionStorage.removeItem('mcp_nexus_workspace_id');
    set({ session: null, isAuthenticated: false });
  },
}));
