import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Ban, CheckCircle2, Copy, Mail, Play, ShieldAlert, Trash2 } from 'lucide-react';
import { authService, serverService, toolService } from '@/services';
import { ToolExecution } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { buildDefaultValuesFromSchema, validatePayloadAgainstSchema } from '@/utils/schemaForm';
import { formatDuration, formatRelativeTime } from '@/lib/formatters';
import {
  DynamicSchemaForm,
  ExecutionStatusBadge,
  JsonEditor,
  OperationBadge,
  PageHeader,
  RiskBadge,
} from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

export default function PlaygroundPage() {
  useDocumentTitle('MCP Playground');
  const [searchParams] = useSearchParams();
  const requestedServerId = searchParams.get('server') ?? '';
  const user = useAuthStore((s) => s.session?.user);
  const addToast = useUiStore((s) => s.addToast);

  const [selectedServerId, setSelectedServerId] = useState<string>(requestedServerId);
  const [selectedToolId, setSelectedToolId] = useState<string>('');
  const [args, setArgs] = useState<Record<string, unknown>>({});
  const [currentExecution, setCurrentExecution] = useState<ToolExecution | null>(null);
  const [history, setHistory] = useState<ToolExecution[]>([]);
  const [cancelledIds, setCancelledIds] = useState<Record<string, boolean>>({});

  const { data: serversData } = useQuery({
    queryKey: ['playground-servers'],
    queryFn: () => serverService.list({ pageSize: 50 }),
  });

  const { data: tools } = useQuery({
    queryKey: ['playground-tools'],
    queryFn: () => toolService.list(),
  });

  const { data: googleStatus } = useQuery({
    queryKey: ['google-status'],
    queryFn: () => authService.getGoogleStatus(),
  });

  const { data: atlassianStatus } = useQuery({
    queryKey: ['atlassian-status'],
    queryFn: () => authService.getAtlassianStatus(),
  });

  const servers = useMemo(() => serversData?.items ?? [], [serversData]);
  const selectedServer = useMemo(
    () => servers.find((s) => s.id === selectedServerId) ?? null,
    [servers, selectedServerId],
  );
  const selectedGoogleState = useMemo(
    () => (googleStatus?.servers ?? []).find((s) => s.serverId === selectedServerId) ?? null,
    [googleStatus, selectedServerId],
  );
  const selectedAtlassianState = useMemo(
    () => (atlassianStatus?.servers ?? []).find((s) => s.serverId === selectedServerId) ?? null,
    [atlassianStatus, selectedServerId],
  );

  const handleConnectAtlassian = async () => {
    try {
      sessionStorage.setItem('atlassian_oauth_return_to', `/playground?server=${selectedServerId}`);
      const res = await authService.startAtlassianOAuth({
        serverIds: selectedServer ? [selectedServer.id] : undefined,
        redirectUri: `${window.location.origin}/auth/atlassian/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to start Jira OAuth',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    }
  };

  const handleConnectGoogle = async () => {
    try {
      sessionStorage.setItem('google_oauth_return_to', '/playground');
      const res = await authService.startGoogleOAuth({
        serverIds: selectedServer ? [selectedServer.id] : undefined,
        redirectUri: `${window.location.origin}/auth/google/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to start Google OAuth',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    }
  };
  const serverTools = useMemo(
    () => (tools ?? []).filter((t) => !selectedServerId || t.serverId === selectedServerId),
    [tools, selectedServerId],
  );
  const activeTool = (tools ?? []).find((t) => t.id === selectedToolId) ?? null;

  useEffect(() => {
    if (requestedServerId && servers.some((s) => s.id === requestedServerId)) {
      setSelectedServerId(requestedServerId);
    } else if (servers.length > 0 && !selectedServerId) {
      setSelectedServerId(servers[0].id);
    }
  }, [servers, selectedServerId, requestedServerId]);

  useEffect(() => {
    if (serverTools.length > 0 && !serverTools.some((t) => t.id === selectedToolId)) {
      const first = serverTools[0];
      setSelectedToolId(first.id);
      setArgs(buildDefaultValuesFromSchema(first.inputSchema));
    }
  }, [serverTools, selectedToolId]);

  const executeMutation = useMutation({
    mutationFn: () => {
      if (!activeTool) throw new Error('Select a tool first');
      const errors = validatePayloadAgainstSchema(args, activeTool.inputSchema);
      if (errors.length > 0) throw new Error(errors[0]);
      return toolService.execute({
        serverId: activeTool.serverId,
        toolId: activeTool.id,
        arguments: args,
        source: 'playground',
        actorName: user?.name,
        actorRole: user?.role,
      });
    },
    onSuccess: (res) => {
      setCurrentExecution(res.execution);
      setHistory((prev) => [res.execution, ...prev.slice(0, 14)]);
      if (res.approvalCreated) {
        addToast({
          title: `Approval staged (${res.approvalCreated.id})`,
          description: 'Write/destructive operation requires approval before completion.',
          variant: 'warning',
        });
      } else if (res.execution.status === 'error') {
        addToast({ title: 'Execution error', description: res.execution.errorMessage, variant: 'error' });
      } else {
        addToast({ title: 'Tool execution completed', variant: 'success' });
      }
    },
    onError: (err: Error) => addToast({ title: 'Invalid request', description: err.message, variant: 'error' }),
  });

  const handleCopyJson = async () => {
    if (!currentExecution) return;
    await navigator.clipboard?.writeText(JSON.stringify(currentExecution, null, 2));
    addToast({ title: 'Copied JSON response to clipboard', variant: 'success' });
  };

  const handleCancel = () => {
    if (!executeMutation.isPending) return;
    setCancelledIds((prev) => ({ ...prev, latest: true }));
    addToast({ title: 'Execution cancellation requested', variant: 'warning' });
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="MCP Playground"
        subtitle="Split-panel interactive tool testing console with schema-driven forms and structured JSON inspection."
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left panel */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Request Builder</CardTitle>
            <CardDescription>Select target server, tool, and input arguments</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-medium">MCP Server</label>
              <Select value={selectedServerId} onValueChange={setSelectedServerId}>
                <SelectTrigger aria-label="Select MCP Server">
                  <SelectValue placeholder="Choose server" />
                </SelectTrigger>
                <SelectContent>
                  {servers.map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.name} ({s.status})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {selectedServer?.authConfig?.mode === 'per_user_oauth' &&
              selectedServer.authConfig.provider === 'google' && (
              <div className="rounded-md border border-border bg-secondary/20 p-2.5 text-xs space-y-2">
                {selectedGoogleState?.connected ? (
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-verdigris-foreground">
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                      Using your Google account (<span className="font-mono">{googleStatus?.email}</span>)
                    </span>
                  </div>
                ) : (
                  <div className="flex flex-col gap-2">
                    <div className="flex items-start gap-1.5 text-amber-700 dark:text-amber-300">
                      <Mail className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                      <span>
                        Connect your own Google account to run tools on {selectedServer.name}.
                      </span>
                    </div>
                    <Button size="sm" type="button" onClick={handleConnectGoogle} disabled={!googleStatus?.configured}>
                      Connect My Google Account
                    </Button>
                  </div>
                )}
              </div>
            )}

            {selectedServer?.authConfig?.mode === 'per_user_oauth' &&
              selectedServer.authConfig.provider === 'atlassian' && (
              <div className="rounded-md border border-border bg-secondary/20 p-2.5 text-xs space-y-2">
                {selectedAtlassianState?.connected ? (
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-verdigris-foreground">
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                      Using your Jira account ({atlassianStatus?.siteName} ·{' '}
                      <span className="font-mono">{atlassianStatus?.email}</span>)
                    </span>
                  </div>
                ) : (
                  <div className="flex flex-col gap-2">
                    <div className="flex items-start gap-1.5 text-amber-700 dark:text-amber-300">
                      <Mail className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                      <span>
                        Connect your own Jira (Atlassian) account to run tools on {selectedServer.name}.
                      </span>
                    </div>
                    <Button size="sm" type="button" onClick={handleConnectAtlassian} disabled={!atlassianStatus?.configured}>
                      {atlassianStatus?.configured ? 'Connect My Jira Account' : 'Jira Client Secret Needed (Settings)'}
                    </Button>
                  </div>
                )}
              </div>
            )}

            <div className="space-y-1.5">
              <label className="text-xs font-medium">Discovered Tool</label>
              <Select
                value={selectedToolId}
                onValueChange={(id) => {
                  setSelectedToolId(id);
                  const found = (tools ?? []).find((t) => t.id === id);
                  setArgs(buildDefaultValuesFromSchema(found?.inputSchema));
                }}
              >
                <SelectTrigger aria-label="Select Tool">
                  <SelectValue placeholder="Choose tool" />
                </SelectTrigger>
                <SelectContent>
                  {serverTools.map((t) => (
                    <SelectItem key={t.id} value={t.id}>
                      {t.name} ({t.operationType})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {activeTool && (
              <>
                <div className="flex flex-wrap items-center gap-1.5 rounded-md border border-border bg-secondary/20 p-2.5 text-xs">
                  <OperationBadge operation={activeTool.operationType} />
                  <RiskBadge risk={activeTool.riskLevel} />
                  {activeTool.requiresApproval && (
                    <Badge variant="warning">
                      <ShieldAlert className="h-3 w-3" />
                      Requires Governance Approval
                    </Badge>
                  )}
                </div>

                {activeTool.requiresApproval && (
                  <div className="rounded-md border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-amber-700 dark:text-amber-300">
                    Policy notice: executing <code className="font-mono">{activeTool.namespacedId}</code> stages an approval request instead of running immediately.
                  </div>
                )}

                <DynamicSchemaForm schema={activeTool.inputSchema} value={args} onChange={setArgs} />

                <div className="flex items-center gap-2 pt-2">
                  <Button
                    className="flex-1"
                    onClick={() => executeMutation.mutate()}
                    disabled={executeMutation.isPending}
                  >
                    <Play className="h-3.5 w-3.5" />
                    {executeMutation.isPending ? 'Executing...' : 'Submit Execution'}
                  </Button>
                  <Button
                    variant="outline"
                    onClick={handleCancel}
                    disabled={!executeMutation.isPending}
                  >
                    <Ban className="h-3.5 w-3.5" />
                    Cancel
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        {/* Right panel */}
        <div className="lg:col-span-7 space-y-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <div>
                <CardTitle>Execution Output</CardTitle>
                <CardDescription>
                  {currentExecution
                    ? `Request ${currentExecution.requestId} · ${formatDuration(currentExecution.durationMs)}`
                    : 'Run a tool to inspect structured and raw JSON results'}
                </CardDescription>
              </div>
              <div className="flex items-center gap-1.5">
                <Button variant="outline" size="sm" onClick={handleCopyJson} disabled={!currentExecution}>
                  <Copy className="h-3.5 w-3.5" />
                  Copy JSON
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setCurrentExecution(null)} disabled={!currentExecution}>
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {!currentExecution ? (
                <div className="rounded-md border border-dashed border-border p-10 text-center text-xs text-muted-foreground">
                  No active execution result. Select parameters on the left and click Submit Execution.
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <ExecutionStatusBadge status={cancelledIds.latest ? 'cancelled' : currentExecution.status} />
                    <Badge variant="outline" className="font-mono">req: {currentExecution.requestId}</Badge>
                    <Badge variant="outline" className="font-mono">corr: {currentExecution.correlationId}</Badge>
                    <Badge variant="outline" className="font-mono">{formatDuration(currentExecution.durationMs)}</Badge>
                  </div>

                  {currentExecution.errorMessage && (
                    <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300">
                      {currentExecution.errorMessage}
                    </div>
                  )}

                  <Tabs defaultValue="structured">
                    <TabsList>
                      <TabsTrigger value="structured">Structured Result</TabsTrigger>
                      <TabsTrigger value="raw">Raw JSON</TabsTrigger>
                      <TabsTrigger value="formatted">Formatted Output</TabsTrigger>
                    </TabsList>
                    <TabsContent value="structured">
                      <JsonEditor
                        value={JSON.stringify(currentExecution.sanitizedOutput ?? { status: currentExecution.status, input: currentExecution.sanitizedInput }, null, 2)}
                        readOnly
                        height={240}
                        ariaLabel="Structured output"
                      />
                    </TabsContent>
                    <TabsContent value="raw">
                      <JsonEditor
                        value={JSON.stringify(currentExecution, null, 2)}
                        readOnly
                        height={240}
                        ariaLabel="Raw JSON output"
                      />
                    </TabsContent>
                    <TabsContent value="formatted">
                      <pre className="max-h-60 overflow-auto rounded-md border border-border bg-background p-3 font-mono text-xs whitespace-pre-wrap">
                        {currentExecution.sanitizedOutput
                          ? `Tool: ${currentExecution.serverName} / ${currentExecution.toolName}\nStatus: ${currentExecution.status}\nDuration: ${formatDuration(currentExecution.durationMs)}\nRecords: ${JSON.stringify(currentExecution.sanitizedOutput, null, 2)}`
                          : `Status: ${currentExecution.status}\n${currentExecution.errorMessage ?? 'Awaiting approval decision.'}`}
                      </pre>
                    </TabsContent>
                  </Tabs>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Session Execution History</CardTitle>
              <CardDescription>Recent playground invocations in this session</CardDescription>
            </CardHeader>
            <CardContent className="divide-y divide-border p-0">
              {history.length === 0 ? (
                <div className="p-4 text-xs text-muted-foreground">No executions recorded in this session yet.</div>
              ) : (
                history.map((item) => (
                  <button
                    key={item.id}
                    onClick={() => setCurrentExecution(item)}
                    className="flex w-full items-center justify-between px-4 py-2.5 text-left text-xs hover:bg-accent/50"
                  >
                    <div>
                      <div className="font-mono font-medium">{item.serverName} · {item.toolName}</div>
                      <div className="text-[11px] text-muted-foreground">{item.requestId} · {formatRelativeTime(item.timestamp)}</div>
                    </div>
                    <ExecutionStatusBadge status={item.status} />
                  </button>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
