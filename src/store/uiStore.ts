import { create } from 'zustand';
import { NotificationItem } from '@/types';

export type ThemeMode = 'dark' | 'light';

export interface ToastItem {
  id: string;
  title: string;
  description?: string;
  variant?: 'default' | 'success' | 'warning' | 'error';
}

interface UiState {
  theme: ThemeMode;
  sidebarCollapsed: boolean;
  mobileNavOpen: boolean;
  globalSearchOpen: boolean;
  notificationsOpen: boolean;
  notifications: NotificationItem[];
  toasts: ToastItem[];
  setTheme: (theme: ThemeMode) => void;
  toggleTheme: () => void;
  toggleSidebar: () => void;
  setMobileNavOpen: (open: boolean) => void;
  setGlobalSearchOpen: (open: boolean) => void;
  setNotificationsOpen: (open: boolean) => void;
  markAllNotificationsRead: () => void;
  addToast: (toast: Omit<ToastItem, 'id'>) => void;
  dismissToast: (id: string) => void;
}

const applyThemeClass = (theme: ThemeMode) => {
  const root = document.documentElement;
  if (theme === 'dark') {
    root.classList.add('dark');
  } else {
    root.classList.remove('dark');
  }
};

export const useUiStore = create<UiState>((set) => ({
  theme: 'light',
  sidebarCollapsed: false,
  mobileNavOpen: false,
  globalSearchOpen: false,
  notificationsOpen: false,
  notifications: [
    {
      id: 'notif-1',
      title: '2 Pending Approvals',
      message: 'restart_deployment & merge_pull_request require operator sign-off.',
      severity: 'warning',
      timestamp: new Date(Date.now() - 11 * 60_000).toISOString(),
      read: false,
      link: '/approvals',
    },
    {
      id: 'notif-2',
      title: 'Document Processing Disconnected',
      message: 'STDIO health probe failed 3 consecutive times.',
      severity: 'error',
      timestamp: new Date(Date.now() - 19 * 60_000).toISOString(),
      read: false,
      link: '/servers/srv-docs-rag',
    },
    {
      id: 'notif-3',
      title: 'Prompt Injection Blocked',
      message: 'Nexus Guard quarantined an anomalous payload on doc-intel.',
      severity: 'info',
      timestamp: new Date(Date.now() - 28 * 60_000).toISOString(),
      read: true,
      link: '/security',
    },
  ],
  toasts: [],
  setTheme: (theme) => {
    applyThemeClass(theme);
    set({ theme });
  },
  toggleTheme: () =>
    set((state) => {
      const next: ThemeMode = state.theme === 'dark' ? 'light' : 'dark';
      applyThemeClass(next);
      return { theme: next };
    }),
  toggleSidebar: () => set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),
  setMobileNavOpen: (open) => set({ mobileNavOpen: open }),
  setGlobalSearchOpen: (open) => set({ globalSearchOpen: open }),
  setNotificationsOpen: (open) => set({ notificationsOpen: open }),
  markAllNotificationsRead: () =>
    set((state) => ({
      notifications: state.notifications.map((n) => ({ ...n, read: true })),
    })),
  addToast: (toast) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    set((state) => ({ toasts: [...state.toasts, { ...toast, id }] }));
    setTimeout(() => {
      set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) }));
    }, 4200);
  },
  dismissToast: (id) => set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
}));
