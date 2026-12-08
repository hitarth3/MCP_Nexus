import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Search, Server, Wrench, ArrowRight } from 'lucide-react';
import { useUiStore } from '@/store/uiStore';
import { NAV_GROUPS } from './navigationConfig';
import { serverService, toolService } from '@/services';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';

export function GlobalSearchDialog() {
  const open = useUiStore((s) => s.globalSearchOpen);
  const setOpen = useUiStore((s) => s.setGlobalSearchOpen);
  const [query, setQuery] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setOpen(!open);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, setOpen]);

  const { data: serversData } = useQuery({
    queryKey: ['global-search-servers'],
    queryFn: () => serverService.list({ pageSize: 50 }),
    enabled: open,
  });

  const { data: toolsData } = useQuery({
    queryKey: ['global-search-tools'],
    queryFn: () => toolService.list(),
    enabled: open,
  });

  const allNavItems = useMemo(() => NAV_GROUPS.flatMap((g) => g.items), []);

  const q = query.trim().toLowerCase();
  const matchedRoutes = allNavItems.filter((i) => !q || i.label.toLowerCase().includes(q)).slice(0, 5);
  const matchedServers = (serversData?.items ?? [])
    .filter((s) => !q || s.name.toLowerCase().includes(q) || s.namespace.toLowerCase().includes(q))
    .slice(0, 4);
  const matchedTools = (toolsData ?? [])
    .filter((t) => !q || t.name.toLowerCase().includes(q) || t.namespacedId.toLowerCase().includes(q))
    .slice(0, 5);

  const go = (path: string) => {
    setOpen(false);
    setQuery('');
    navigate(path);
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="max-w-xl p-0 overflow-hidden gap-0">
        <DialogHeader className="sr-only">
          <DialogTitle>Global Search</DialogTitle>
        </DialogHeader>
        <div className="flex items-center border-b border-border px-3">
          <Search className="h-4 w-4 text-muted-foreground shrink-0" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to page, MCP server, or tool..."
            className="border-0 shadow-none focus-visible:ring-0 h-10"
            autoFocus
          />
        </div>
        <div className="max-h-80 overflow-y-auto p-2 space-y-3">
          {matchedRoutes.length > 0 && (
            <div>
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Navigation
              </div>
              {matchedRoutes.map((route) => {
                const Icon = route.icon;
                return (
                  <button
                    key={route.path}
                    onClick={() => go(route.path)}
                    className="flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-xs hover:bg-accent"
                  >
                    <span className="flex items-center gap-2">
                      <Icon className="h-3.5 w-3.5 text-muted-foreground" />
                      {route.label}
                    </span>
                    <ArrowRight className="h-3 w-3 text-muted-foreground" />
                  </button>
                );
              })}
            </div>
          )}

          {matchedServers.length > 0 && (
            <div>
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                MCP Servers
              </div>
              {matchedServers.map((srv) => (
                <button
                  key={srv.id}
                  onClick={() => go(`/servers/${srv.id}`)}
                  className="flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-xs hover:bg-accent"
                >
                  <span className="flex items-center gap-2">
                    <Server className="h-3.5 w-3.5 text-primary" />
                    <span>{srv.name}</span>
                    <span className="font-mono text-[11px] text-muted-foreground">{srv.namespace}</span>
                  </span>
                  <span className="text-[11px] text-muted-foreground">{srv.status}</span>
                </button>
              ))}
            </div>
          )}

          {matchedTools.length > 0 && (
            <div>
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Discovered Tools
              </div>
              {matchedTools.map((tool) => (
                <button
                  key={tool.id}
                  onClick={() => go('/tools')}
                  className="flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-xs hover:bg-accent"
                >
                  <span className="flex items-center gap-2">
                    <Wrench className="h-3.5 w-3.5 text-emerald-400" />
                    <span className="font-mono">{tool.namespacedId}</span>
                  </span>
                  <span className="text-[11px] text-muted-foreground">{tool.operationType}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
