import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  CheckCircle2,
  Mail,
  MoreHorizontal,
  Plug,
  PlugZap,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Trash2,
  Unplug,
  Zap,
} from 'lucide-react';
import { authService, serverService } from '@/services';
import { CreateServerPayload, McpServer } from '@/types';
import { useDebounce, useDocumentTitle } from '@/hooks';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { hasPermission } from '@/utils/rbac';
import { formatDuration, formatRelativeTime } from '@/lib/formatters';
import {
  ColumnDef,
  ConfirmDialog,
  DataTable,
  ErrorState,
  PageHeader,
  PermissionGuard,
  ServerStatusBadge,
} from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { ServerFormDialog } from '@/features/servers/ServerFormDialog';

export default function ServersPage() {
  useDocumentTitle('MCP Servers');
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.session?.user);
  const addToast = useUiStore((s) => s.addToast);
  const canManageServers = hasPermission(user?.role, 'servers:write');
  const canDeleteServers = hasPermission(user?.role, 'servers:delete');

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [transportFilter, setTransportFilter] = useState('all');
  const [page, setPage] = useState(1);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingServer, setEditingServer] = useState<McpServer | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<McpServer | null>(null);

  const debouncedSearch = useDebounce(search, 250);

  const { data: googleStatus, refetch: refetchGoogleStatus } = useQuery({
    queryKey: ['google-status'],
    queryFn: () => authService.getGoogleStatus(),
  });

  const startGoogleConnect = async () => {
    try {
      sessionStorage.setItem('google_oauth_return_to', '/servers');
      const res = await authService.startGoogleOAuth({
        serverIds: googleStatus?.servers.map((s) => s.serverId),
        redirectUri: `${window.location.origin}/auth/google/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to start Google authorization',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    }
  };

  const handleGoogleDisconnect = async () => {
    await authService.disconnectGoogle();
    await refetchGoogleStatus();
    addToast({ title: 'Disconnected your personal Google account', variant: 'default' });
  };

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['servers', debouncedSearch, statusFilter, transportFilter, page],
    queryFn: () =>
      serverService.list({
        search: debouncedSearch,
        status: statusFilter,
        transport: transportFilter,
        page,
        pageSize: 10,
      }),
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['servers'] });
    queryClient.invalidateQueries({ queryKey: ['dashboard'] });
  };

  const createMutation = useMutation({
    mutationFn: (payload: CreateServerPayload) =>
      editingServer ? serverService.update(editingServer.id, payload) : serverService.create(payload),
    onSuccess: () => {
      invalidate();
      addToast({
        title: editingServer ? 'Server configuration updated' : 'MCP server registered',
        variant: 'success',
      });
    },
    onError: (err: Error) => {
      addToast({ title: 'Failed to save server', description: err.message, variant: 'error' });
    },
  });

  const actionMutation = useMutation({
    mutationFn: async ({ id, action }: { id: string; action: 'connect' | 'disconnect' | 'reconnect' | 'test' | 'sync' | 'toggle' | 'delete' }) => {
      if (action === 'connect') return serverService.connect(id);
      if (action === 'disconnect') return serverService.disconnect(id);
      if (action === 'reconnect') return serverService.reconnect(id);
      if (action === 'test') return serverService.testConnection(id);
      if (action === 'sync') return serverService.syncCapabilities(id);
      if (action === 'toggle') return serverService.toggleDisable(id);
      return serverService.remove(id);
    },
    onSuccess: (res, vars) => {
      invalidate();
      if (vars.action === 'test' && res && 'message' in res) {
        addToast({
          title: res.reachable ? 'Connection test passed' : 'Connection test failed',
          description: res.message,
          variant: res.reachable ? 'success' : 'warning',
        });
      } else if (vars.action === 'sync' && res && 'syncedTools' in res) {
        addToast({
          title: 'Capabilities synchronized',
          description: `${res.syncedTools} tools, ${res.syncedResources} resources, ${res.syncedPrompts} prompts`,
          variant: 'success',
        });
      } else {
        addToast({ title: `Server ${vars.action} completed`, variant: 'success' });
      }
    },
    onError: (err: Error) => {
      addToast({ title: 'Server action failed', description: err.message, variant: 'error' });
    },
  });

  const columns: ColumnDef<McpServer>[] = [
    {
      key: 'name',
      header: 'Server',
      render: (srv) => (
        <div>
          <Link to={`/servers/${srv.id}`} className="font-medium text-foreground hover:text-primary">
            {srv.name}
          </Link>
          <div className="font-mono text-[11px] text-muted-foreground">{srv.namespace}</div>
        </div>
      ),
    },
    {
      key: 'transport',
      header: 'Transport / Auth',
      render: (srv) => (
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="outline" className="font-mono">
            {srv.transport === 'streamable_http' ? 'Streamable HTTP' : 'STDIO'}
          </Badge>
          {srv.authConfig?.mode === 'per_user_oauth' && (
            <Badge variant="outline" className="border-primary/40 bg-primary/10 text-primary">
              {srv.authConfig.provider === 'atlassian' ? 'Per-User Atlassian' : 'Per-User Google'}
            </Badge>
          )}
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (srv) => (
        <div className="flex items-center gap-1.5">
          <ServerStatusBadge status={srv.status} />
          {srv.circuitState === 'open' && <Badge variant="destructive">Circuit Open</Badge>}
        </div>
      ),
    },
    {
      key: 'protocolVersion',
      header: 'Protocol',
      render: (srv) => <span className="font-mono text-muted-foreground">{srv.protocolVersion}</span>,
    },
    {
      key: 'capabilities',
      header: 'Tools / Res / Prompts',
      render: (srv) => (
        <span className="font-mono text-foreground">
          {srv.toolCount} / {srv.resourceCount} / {srv.promptCount}
        </span>
      ),
    },
    {
      key: 'latency',
      header: 'Latency',
      render: (srv) => <span className="font-mono text-muted-foreground">{formatDuration(srv.latencyMs)}</span>,
    },
    {
      key: 'lastHealthCheck',
      header: 'Last Health Check',
      render: (srv) => <span className="text-muted-foreground">{formatRelativeTime(srv.lastHealthCheck)}</span>,
    },
    {
      key: 'actions',
      header: '',
      className: 'text-right',
      render: (srv) => (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label={`Actions for ${srv.name}`} onClick={(e) => e.stopPropagation()}>
              <MoreHorizontal className="h-4 w-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" onClick={(e) => e.stopPropagation()}>
            <DropdownMenuItem onClick={() => navigate(`/servers/${srv.id}`)}>Inspect Details</DropdownMenuItem>
            {canManageServers && (
              <>
                <DropdownMenuItem
                  onClick={() => {
                    setEditingServer(srv);
                    setModalOpen(true);
                  }}
                >
                  <Settings2 className="h-3.5 w-3.5" />
                  Edit Configuration
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                {srv.status === 'disconnected' ? (
                  <DropdownMenuItem onClick={() => actionMutation.mutate({ id: srv.id, action: 'connect' })}>
                    <Plug className="h-3.5 w-3.5" />
                    Connect
                  </DropdownMenuItem>
                ) : (
                  <DropdownMenuItem onClick={() => actionMutation.mutate({ id: srv.id, action: 'disconnect' })}>
                    <Unplug className="h-3.5 w-3.5" />
                    Disconnect
                  </DropdownMenuItem>
                )}
                <DropdownMenuItem onClick={() => actionMutation.mutate({ id: srv.id, action: 'reconnect' })}>
                  <PlugZap className="h-3.5 w-3.5" />
                  Reconnect
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => actionMutation.mutate({ id: srv.id, action: 'test' })}>
                  <Zap className="h-3.5 w-3.5" />
                  Test Connection
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => actionMutation.mutate({ id: srv.id, action: 'sync' })}>
                  <RefreshCw className="h-3.5 w-3.5" />
                  Synchronize Capabilities
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => actionMutation.mutate({ id: srv.id, action: 'toggle' })}>
                  {srv.enabled ? 'Disable Server' : 'Enable Server'}
                </DropdownMenuItem>
              </>
            )}
            {canDeleteServers && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  className="text-rose-400 focus:text-rose-400"
                  onClick={() => setDeleteTarget(srv)}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Delete Server
                </DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <PageHeader
        title="MCP Server Management"
        subtitle="View Admin-registered MCP servers and manage your own per-user OAuth connections."
        actions={
          <PermissionGuard action="servers:write">
            <Button
              onClick={() => {
                setEditingServer(null);
                setModalOpen(true);
              }}
            >
              <Plus className="h-3.5 w-3.5" />
              Add MCP Server
            </Button>
          </PermissionGuard>
        }
      />

      {googleStatus && (googleStatus.servers?.length ?? 0) > 0 && (
        <div className="flex flex-col gap-2 rounded-md border border-border bg-secondary/20 p-3 sm:flex-row sm:items-center sm:justify-between text-xs">
          <div className="flex items-start gap-2.5">
            <Mail className="h-4 w-4 text-primary mt-0.5 shrink-0" />
            <div>
              {googleStatus.connected ? (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium text-foreground">
                    Your Google Account is connected as <span className="font-mono text-primary">{googleStatus.email}</span>
                  </span>
                  <Badge variant="success" className="text-[10px]">
                    <CheckCircle2 className="h-3 w-3 mr-1" />
                    Per-User Isolated
                  </Badge>
                </div>
              ) : (
                <div className="font-medium text-foreground">
                  Connect your own Google account to run {googleStatus.servers.map((s) => s.name).join(', ')} tools with your personal credentials.
                </div>
              )}
              <div className="text-[11px] text-muted-foreground mt-0.5">
                Admin lists the server; your own Google OAuth token is encrypted and isolated strictly to your user ID.
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Button size="sm" variant={googleStatus.connected ? 'outline' : 'default'} onClick={startGoogleConnect} disabled={!googleStatus.configured}>
              {googleStatus.connected ? 'Reconnect / Update Scopes' : 'Sign in with Google'}
            </Button>
            {googleStatus.connected && (
              <Button size="sm" variant="ghost" onClick={handleGoogleDisconnect}>
                Disconnect
              </Button>
            )}
          </div>
        </div>
      )}

      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by server name, namespace, or tag..."
            className="pl-8"
          />
        </div>
        <div className="flex items-center gap-2">
          <Select
            value={statusFilter}
            onValueChange={(v) => {
              setStatusFilter(v);
              setPage(1);
            }}
          >
            <SelectTrigger className="w-36" aria-label="Filter by status">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Statuses</SelectItem>
              <SelectItem value="healthy">Healthy</SelectItem>
              <SelectItem value="degraded">Degraded</SelectItem>
              <SelectItem value="disconnected">Disconnected</SelectItem>
              <SelectItem value="disabled">Disabled</SelectItem>
            </SelectContent>
          </Select>

          <Select
            value={transportFilter}
            onValueChange={(v) => {
              setTransportFilter(v);
              setPage(1);
            }}
          >
            <SelectTrigger className="w-40" aria-label="Filter by transport">
              <SelectValue placeholder="Transport" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Transports</SelectItem>
              <SelectItem value="stdio">STDIO</SelectItem>
              <SelectItem value="streamable_http">Streamable HTTP</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {isError ? (
        <ErrorState message={error instanceof Error ? error.message : 'Failed to load servers'} onRetry={() => refetch()} />
      ) : (
        <DataTable
          data={data?.items ?? []}
          columns={columns}
          getRowKey={(s) => s.id}
          isLoading={isLoading}
          page={data?.page}
          totalPages={data?.totalPages}
          onPageChange={setPage}
          onRowClick={(srv) => navigate(`/servers/${srv.id}`)}
          emptyTitle="No matching MCP servers"
          emptyDescription="Adjust your search filters or register a new MCP server."
        />
      )}

      <ServerFormDialog
        open={modalOpen}
        onOpenChange={setModalOpen}
        editingServer={editingServer}
        isSubmitting={createMutation.isPending}
        onSubmit={async (payload) => {
          await createMutation.mutateAsync(payload);
        }}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={`Delete ${deleteTarget?.name ?? 'server'}?`}
        description="This removes the server registration and its discovered tools from the gateway catalog."
        confirmLabel="Delete Server"
        destructive
        onConfirm={() => {
          if (deleteTarget) {
            actionMutation.mutate({ id: deleteTarget.id, action: 'delete' });
          }
        }}
      />
    </div>
  );
}
