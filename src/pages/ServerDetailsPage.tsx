import { useParams, Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Plug, PlugZap, RefreshCw, Unplug, Zap } from 'lucide-react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip as RechartsTooltip, XAxis, YAxis } from 'recharts';
import { serverService } from '@/services';
import { useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { formatDuration, formatPercent, formatRelativeTime, formatTimestamp, maskSecret } from '@/lib/formatters';
import {
  ErrorState,
  ExecutionStatusBadge,
  JsonEditor,
  OperationBadge,
  PageHeader,
  PageSkeleton,
  RiskBadge,
  ServerStatusBadge,
} from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

export default function ServerDetailsPage() {
  const { serverId = '' } = useParams();
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['server-details', serverId],
    queryFn: () => serverService.getDetails(serverId),
    enabled: Boolean(serverId),
  });

  useDocumentTitle(data?.server.name ?? 'Server Details');

  const actionMutation = useMutation({
    mutationFn: async (action: 'connect' | 'disconnect' | 'reconnect' | 'test' | 'sync') => {
      if (action === 'connect') return serverService.connect(serverId);
      if (action === 'disconnect') return serverService.disconnect(serverId);
      if (action === 'reconnect') return serverService.reconnect(serverId);
      if (action === 'test') return serverService.testConnection(serverId);
      return serverService.syncCapabilities(serverId);
    },
    onSuccess: (res, action) => {
      queryClient.invalidateQueries({ queryKey: ['server-details', serverId] });
      queryClient.invalidateQueries({ queryKey: ['servers'] });
      if (action === 'test' && res && 'message' in res) {
        addToast({ title: res.reachable ? 'Connection healthy' : 'Connection unreachable', description: res.message, variant: res.reachable ? 'success' : 'warning' });
      } else {
        addToast({ title: `Server ${action} completed`, variant: 'success' });
      }
    },
    onError: (err: Error) => addToast({ title: 'Action failed', description: err.message, variant: 'error' }),
  });

  if (isLoading) return <PageSkeleton />;
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : 'Unable to load server details'} onRetry={() => refetch()} />;
  }

  const { server, tools, resources, prompts, protocolMessages, executions } = data;

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <Link to="/servers" className="inline-flex items-center gap-1 hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to MCP Servers
        </Link>
      </div>

      <PageHeader
        title={server.name}
        subtitle={server.description}
        badge={
          <div className="flex items-center gap-1.5">
            <ServerStatusBadge status={server.status} />
            <Badge variant="outline" className="font-mono">{server.namespace}</Badge>
            <Badge variant="outline" className="font-mono">{server.protocolVersion}</Badge>
          </div>
        }
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => actionMutation.mutate('test')}>
              <Zap className="h-3.5 w-3.5" />
              Test Connection
            </Button>
            <Button variant="outline" size="sm" onClick={() => actionMutation.mutate('sync')}>
              <RefreshCw className="h-3.5 w-3.5" />
              Sync Capabilities
            </Button>
            {server.status === 'disconnected' ? (
              <Button size="sm" onClick={() => actionMutation.mutate('connect')}>
                <Plug className="h-3.5 w-3.5" />
                Connect
              </Button>
            ) : (
              <>
                <Button variant="outline" size="sm" onClick={() => actionMutation.mutate('reconnect')}>
                  <PlugZap className="h-3.5 w-3.5" />
                  Reconnect
                </Button>
                <Button variant="destructive" size="sm" onClick={() => actionMutation.mutate('disconnect')}>
                  <Unplug className="h-3.5 w-3.5" />
                  Disconnect
                </Button>
              </>
            )}
          </>
        }
      />

      <Tabs defaultValue="overview">
        <TabsList className="flex flex-wrap h-auto">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="tools">Tools ({tools.length})</TabsTrigger>
          <TabsTrigger value="resources">Resources ({resources.length})</TabsTrigger>
          <TabsTrigger value="prompts">Prompts ({prompts.length})</TabsTrigger>
          <TabsTrigger value="configuration">Configuration</TabsTrigger>
          <TabsTrigger value="capabilities">Capabilities</TabsTrigger>
          <TabsTrigger value="health">Health</TabsTrigger>
          <TabsTrigger value="protocol">Protocol Messages ({protocolMessages.length})</TabsTrigger>
          <TabsTrigger value="logs">Execution Logs ({executions.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="p-3.5">
              <div className="text-xs text-muted-foreground">Transport</div>
              <div className="mt-1 font-mono text-sm font-semibold">{server.transport}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-muted-foreground">Current Latency</div>
              <div className="mt-1 font-mono text-sm font-semibold">{formatDuration(server.latencyMs)}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-muted-foreground">Uptime (30d)</div>
              <div className="mt-1 font-mono text-sm font-semibold">{formatPercent(server.uptimePercent, 2)}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-muted-foreground">Owner Team</div>
              <div className="mt-1 text-sm font-semibold">{server.ownerTeam}</div>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Metadata & Tags</CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
              <div><span className="text-muted-foreground">Trust Level:</span> <Badge variant="secondary" className="ml-1 capitalize">{server.trustLevel}</Badge></div>
              <div><span className="text-muted-foreground">Lifecycle Init Supported:</span> <span className="ml-1 font-mono">{server.supportsLifecycleInit ? 'yes' : 'no'}</span></div>
              <div><span className="text-muted-foreground">Last Health Check:</span> <span className="ml-1">{formatTimestamp(server.lastHealthCheck)}</span></div>
              <div><span className="text-muted-foreground">Last Capability Sync:</span> <span className="ml-1">{formatRelativeTime(server.lastSyncedAt)}</span></div>
              <div className="sm:col-span-2 flex items-center gap-1.5 flex-wrap">
                <span className="text-muted-foreground">Tags:</span>
                {server.tags.map((t) => <Badge key={t} variant="outline">{t}</Badge>)}
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="tools" className="space-y-3">
          {tools.length === 0 ? (
            <Card className="p-6 text-center text-xs text-muted-foreground">No tools discovered on this server.</Card>
          ) : (
            tools.map((tool) => (
              <Card key={tool.id} className="p-4 space-y-2">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <div className="font-mono text-xs font-semibold text-foreground">{tool.namespacedId}</div>
                    <p className="text-xs text-muted-foreground mt-0.5">{tool.description}</p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <OperationBadge operation={tool.operationType} />
                    <RiskBadge risk={tool.riskLevel} />
                  </div>
                </div>
                <JsonEditor value={JSON.stringify(tool.inputSchema, null, 2)} readOnly height={150} ariaLabel={`${tool.name} schema`} />
              </Card>
            ))
          )}
        </TabsContent>

        <TabsContent value="resources" className="space-y-3">
          {resources.length === 0 ? (
            <Card className="p-6 text-center text-xs text-muted-foreground">No resources exposed by this server.</Card>
          ) : (
            resources.map((res) => (
              <Card key={res.id} className="p-4 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold">{res.name}</span>
                  <Badge variant="outline" className="font-mono">{res.mimeType}</Badge>
                </div>
                <div className="font-mono text-[11px] text-primary">{res.uri}</div>
                <p className="text-xs text-muted-foreground">{res.description}</p>
              </Card>
            ))
          )}
        </TabsContent>

        <TabsContent value="prompts" className="space-y-3">
          {prompts.length === 0 ? (
            <Card className="p-6 text-center text-xs text-muted-foreground">No prompts exposed by this server.</Card>
          ) : (
            prompts.map((p) => (
              <Card key={p.id} className="p-4 space-y-1.5">
                <div className="font-mono text-xs font-semibold">{p.name}</div>
                <p className="text-xs text-muted-foreground">{p.description}</p>
                <div className="text-[11px] text-muted-foreground">
                  Arguments: {p.arguments.map((a) => a.name).join(', ') || 'none'}
                </div>
              </Card>
            ))
          )}
        </TabsContent>

        <TabsContent value="configuration">
          <Card>
            <CardHeader>
              <CardTitle>Transport Configuration</CardTitle>
              <CardDescription>Credential values are masked and reference-only</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {server.stdioConfig && (
                <div className="space-y-2">
                  <div><span className="text-muted-foreground">Command:</span> <code className="ml-1 font-mono">{server.stdioConfig.command} {server.stdioConfig.args.join(' ')}</code></div>
                  <div><span className="text-muted-foreground">Working Directory:</span> <code className="ml-1 font-mono">{server.stdioConfig.cwd ?? '—'}</code></div>
                  <div>
                    <div className="text-muted-foreground mb-1">Environment References:</div>
                    <pre className="rounded border border-border bg-background p-2.5 font-mono text-[11px]">
                      {Object.entries(server.stdioConfig.envRefs).map(([k, v]) => `${k}=${maskSecret(v)}`).join('\n') || 'None'}
                    </pre>
                  </div>
                </div>
              )}
              {server.httpConfig && (
                <div className="space-y-2">
                  <div><span className="text-muted-foreground">Endpoint URL:</span> <code className="ml-1 font-mono">{server.httpConfig.endpointUrl}</code></div>
                  <div><span className="text-muted-foreground">Auth Type:</span> <Badge variant="outline" className="ml-1">{server.httpConfig.authType}</Badge></div>
                  <div><span className="text-muted-foreground">Credential Ref:</span> <code className="ml-1 font-mono">{maskSecret(server.httpConfig.credentialRef)}</code></div>
                  <div><span className="text-muted-foreground">Timeout:</span> <span className="ml-1 font-mono">{server.httpConfig.timeoutMs}ms</span></div>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="capabilities">
          <Card>
            <CardHeader>
              <CardTitle>Negotiated MCP Capabilities</CardTitle>
              <CardDescription>Protocol version {server.protocolVersion}</CardDescription>
            </CardHeader>
            <CardContent>
              <JsonEditor value={JSON.stringify(server.capabilities, null, 2)} readOnly height={220} ariaLabel="Capabilities JSON" />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="health">
          <Card>
            <CardHeader>
              <CardTitle>Latency History</CardTitle>
              <CardDescription>Recent probe latency samples (ms)</CardDescription>
            </CardHeader>
            <CardContent className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={server.latencyHistory}>
                  <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                  <XAxis dataKey="time" stroke="hsl(var(--muted-foreground))" fontSize={11} />
                  <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                  <RechartsTooltip contentStyle={{ backgroundColor: 'hsl(var(--card))', borderColor: 'hsl(var(--border))', fontSize: '12px' }} />
                  <Line type="monotone" dataKey="latencyMs" stroke="#6366f1" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="protocol" className="space-y-3">
          {protocolMessages.length === 0 ? (
            <Card className="p-6 text-center text-xs text-muted-foreground">No captured protocol messages for this server yet.</Card>
          ) : (
            protocolMessages.map((msg) => (
              <Card key={msg.id} className="p-4 space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <Badge variant="outline" className="font-mono">{msg.method}</Badge>
                    <span className="font-mono text-muted-foreground">id: {msg.requestId}</span>
                  </div>
                  <span className="font-mono text-muted-foreground">{msg.statusCode} · {msg.durationMs}ms</span>
                </div>
                <JsonEditor value={JSON.stringify({ request: msg.requestPayload, response: msg.responsePayload }, null, 2)} readOnly height={160} />
              </Card>
            ))
          )}
        </TabsContent>

        <TabsContent value="logs" className="space-y-2">
          {executions.length === 0 ? (
            <Card className="p-6 text-center text-xs text-muted-foreground">No recent tool executions recorded for this server.</Card>
          ) : (
            executions.map((exec) => (
              <Card key={exec.id} className="flex items-center justify-between p-3.5 text-xs">
                <div>
                  <div className="font-mono font-medium">{exec.toolName}</div>
                  <div className="text-[11px] text-muted-foreground">{exec.userName} · {exec.correlationId} · {formatTimestamp(exec.timestamp)}</div>
                </div>
                <div className="flex items-center gap-2.5">
                  <span className="font-mono text-muted-foreground">{formatDuration(exec.durationMs)}</span>
                  <ExecutionStatusBadge status={exec.status} />
                </div>
              </Card>
            ))
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}
