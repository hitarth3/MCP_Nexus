import { cn } from '@/lib/cn';

interface LogoProps {
  className?: string;
  compact?: boolean;
  tone?: 'default' | 'rail';
}

export function NexusLogo({ className, compact = false, tone = 'default' }: LogoProps) {
  const isRail = tone === 'rail';
  return (
    <div className={cn('flex items-center gap-2.5 select-none', className)}>
      <div className="relative flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.1">
          <circle cx="12" cy="12" r="2.7" />
          <circle cx="5.2" cy="6.2" r="1.8" />
          <circle cx="18.8" cy="6.2" r="1.8" />
          <circle cx="5.2" cy="17.8" r="1.8" />
          <circle cx="18.8" cy="17.8" r="1.8" />
          <path d="M6.8 7.6 9.8 10.2M17.2 7.6 14.2 10.2M6.8 16.4 9.8 13.8M17.2 16.4 14.2 13.8" />
        </svg>
      </div>
      {!compact && (
        <div className="flex flex-col leading-none">
          <span
            className={cn(
              'font-display text-sm font-bold tracking-tight',
              isRail ? 'text-rail-foreground' : 'text-foreground',
            )}
          >
            MCP Nexus
          </span>
          <span
            className={cn(
              'text-[10px] font-medium uppercase tracking-wider',
              isRail ? 'text-rail-muted' : 'text-muted-foreground',
            )}
          >
            Workspace Gateway
          </span>
        </div>
      )}
    </div>
  );
}
