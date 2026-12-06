import { useEffect, useState } from 'react';
import { useAuthStore } from '@/store/authStore';
import { PermissionAction } from '@/types';
import { hasPermission } from '@/utils/rbac';

export function useDebounce<T>(value: T, delayMs = 250): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

export function usePermission(action: PermissionAction): boolean {
  const role = useAuthStore((s) => s.session?.user.role);
  return hasPermission(role, action);
}

export function useDocumentTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · MCP Nexus`;
  }, [title]);
}
