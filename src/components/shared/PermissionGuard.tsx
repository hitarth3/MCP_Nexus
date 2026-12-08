import * as React from 'react';
import { Lock } from 'lucide-react';
import { PermissionAction } from '@/types';
import { usePermission } from '@/hooks';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';

interface PermissionGuardProps {
  action: PermissionAction;
  children: React.ReactNode;
  fallback?: React.ReactNode;
  mode?: 'hide' | 'disable';
}

/**
 * UX-only permission guard. Real security enforcement belongs in the FastAPI backend.
 */
export function PermissionGuard({ action, children, fallback = null, mode = 'disable' }: PermissionGuardProps) {
  const allowed = usePermission(action);

  if (allowed) return <>{children}</>;
  if (mode === 'hide') return <>{fallback}</>;

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex items-center gap-1 opacity-50 cursor-not-allowed">
          <Lock className="h-3 w-3 text-muted-foreground" />
          <span className="pointer-events-none">{children}</span>
        </span>
      </TooltipTrigger>
      <TooltipContent>
        Your current role lacks permission ({action}) to access this control.
      </TooltipContent>
    </Tooltip>
  );
}
