import { useState } from 'react';
import { NavLink } from 'react-router-dom';
import { PanelLeftClose, PanelLeftOpen, X } from 'lucide-react';
import { DEVELOPER_NAV_GROUPS, NAV_GROUPS } from './navigationConfig';
import { NexusLogo } from '@/assets/Logo';
import { cn } from '@/lib/cn';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';

export function Sidebar() {
  const userRole = useAuthStore((s) => s.session?.user?.role);
  const [showFullNav, setShowFullNav] = useState(false);
  const collapsed = useUiStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useUiStore((s) => s.toggleSidebar);
  const mobileNavOpen = useUiStore((s) => s.mobileNavOpen);
  const setMobileNavOpen = useUiStore((s) => s.setMobileNavOpen);
  const isSimpleDeveloperView = userRole === 'developer' && !showFullNav;
  const navGroups = isSimpleDeveloperView ? DEVELOPER_NAV_GROUPS : NAV_GROUPS;

  const navContent = (isMobile = false) => (
    <div className="flex h-full flex-col border-r border-rail-border bg-rail text-rail-foreground">
      <div
        className={cn(
          'flex h-12 shrink-0 items-center border-b border-rail-border px-3',
          collapsed && !isMobile ? 'justify-center' : 'justify-between',
        )}
      >
        <NexusLogo compact={collapsed && !isMobile} tone="rail" />
        {isMobile ? (
          <button
            onClick={() => setMobileNavOpen(false)}
            className="rounded p-1 text-rail-muted hover:bg-rail-active hover:text-rail-foreground transition-colors"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        ) : (
          !collapsed && (
            <button
              onClick={toggleSidebar}
              className="rounded p-1 text-rail-muted hover:bg-rail-active hover:text-rail-foreground transition-colors"
              aria-label="Collapse sidebar"
              title="Collapse sidebar"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          )
        )}
      </div>

      <nav className="flex-1 overflow-y-auto px-2.5 py-3.5 space-y-4" aria-label="Primary navigation">
        {navGroups.map((group) => (
          <div key={group.title} className="space-y-1">
            {(!collapsed || isMobile) && (
              <div className="px-2 pb-0.5 text-[10px] font-semibold uppercase tracking-wider text-rail-muted">
                {group.title}
              </div>
            )}
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                const link = (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    onClick={() => isMobile && setMobileNavOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        'flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-all duration-150',
                        collapsed && !isMobile && 'justify-center px-2',
                        isActive
                          ? 'bg-rail-active text-rail-foreground border border-rail-border shadow-sm'
                          : 'text-rail-muted hover:bg-rail-active/60 hover:text-rail-foreground border border-transparent',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <Icon className={cn('h-3.5 w-3.5 shrink-0 transition-colors', isActive && 'text-primary')} />
                        {(!collapsed || isMobile) && <span className="truncate flex-1">{item.label}</span>}
                        {(!collapsed || isMobile) && isActive && (
                          <span className="h-1.5 w-1.5 rounded-full bg-primary shrink-0" />
                        )}
                      </>
                    )}
                  </NavLink>
                );

                if (collapsed && !isMobile) {
                  return (
                    <Tooltip key={item.path}>
                      <TooltipTrigger asChild>{link}</TooltipTrigger>
                      <TooltipContent side="right">{item.label}</TooltipContent>
                    </Tooltip>
                  );
                }

                return link;
              })}
            </div>
          </div>
        ))}
      </nav>

      {userRole === 'developer' && (!collapsed || isMobile) && (
        <div className="border-t border-rail-border p-2.5">
          <button
            type="button"
            onClick={() => setShowFullNav((v) => !v)}
            className="w-full rounded-lg px-2.5 py-1.5 text-left text-[11px] font-medium text-rail-muted hover:bg-rail-active hover:text-rail-foreground transition-colors"
          >
            {showFullNav ? '← Simple Developer View' : 'Show Full Infrastructure Views'}
          </button>
        </div>
      )}

      {collapsed && !isMobile && (
        <div className="border-t border-rail-border p-2 flex justify-center">
          <button
            onClick={toggleSidebar}
            className="rounded p-1.5 text-rail-muted hover:bg-rail-active hover:text-rail-foreground transition-colors"
            aria-label="Expand sidebar"
            title="Expand sidebar"
          >
            <PanelLeftOpen className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );

  return (
    <>
      <aside className={cn('hidden lg:block shrink-0 transition-all duration-150', collapsed ? 'w-14' : 'w-56')}>
        {navContent(false)}
      </aside>
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/60" onClick={() => setMobileNavOpen(false)} />
          <div className="relative z-10 w-64 max-w-[80vw] h-full">{navContent(true)}</div>
        </div>
      )}
    </>
  );
}
