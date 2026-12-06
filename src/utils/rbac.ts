import { PermissionAction, UserRole } from '@/types';

/**
 * Frontend-only RBAC permission map for UX gating.
 * NOTE: Actual authorization must always be enforced by the FastAPI backend / MCP gateway.
 */
export const ROLE_PERMISSIONS: Record<UserRole, PermissionAction[]> = {
  administrator: [
    'servers:read',
    'servers:write',
    'servers:delete',
    'tools:read',
    'tools:execute_read',
    'tools:execute_write',
    'resources:read',
    'prompts:read',
    'workflows:read',
    'workflows:write',
    'approvals:read',
    'approvals:decide',
    'security:read',
    'security:write',
    'analytics:read',
    'audit:read',
    'settings:read',
    'settings:write',
  ],
  developer: [
    'servers:read',
    'tools:read',
    'tools:execute_read',
    'tools:execute_write',
    'resources:read',
    'prompts:read',
    'workflows:read',
    'workflows:write',
    'approvals:read',
    'security:read',
    'analytics:read',
    'audit:read',
    'settings:read',
  ],
  operator: [
    'servers:read',
    'servers:write',
    'tools:read',
    'tools:execute_read',
    'resources:read',
    'prompts:read',
    'workflows:read',
    'approvals:read',
    'approvals:decide',
    'security:read',
    'analytics:read',
    'audit:read',
    'settings:read',
  ],
  viewer: [
    'servers:read',
    'tools:read',
    'resources:read',
    'prompts:read',
    'workflows:read',
    'approvals:read',
    'security:read',
    'analytics:read',
    'audit:read',
    'settings:read',
  ],
};

export function hasPermission(role: UserRole | undefined, action: PermissionAction): boolean {
  if (!role) return false;
  return ROLE_PERMISSIONS[role]?.includes(action) ?? false;
}
