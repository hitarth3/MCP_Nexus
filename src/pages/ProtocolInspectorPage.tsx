import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, RotateCcw, Send } from 'lucide-react';
import { inspectorService, serverService } from '@/services';
import { ProtocolMessage } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { supportsLifecycleInitialize } from '@/utils/jsonRpc';
import { formatDuration, formatTimestamp } from '@/lib/formatters';
import { JsonEditor, PageHeader } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';

const BASE_METHODS = ['tools/list', 'tools/call', 'resources/list', 'resources/read', 'prompts/list', 'prompts/get'];

export default function ProtocolInspectorPage() {
  useDocumentTitle('Protocol Inspector');
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);

  const [serverId, setServerId] = useState('');
  const [method, setMethod] = useState('tools/list');
  const [paramsJson, setParamsJson] = useState('{}');
  const [allowWriteReplay, setAllowWriteReplay] = useState(false);
  const [diagnosticMode, setDiagnosticMode] = useState(false);
  const [selectedMsg, setSelectedMsg] = useState<ProtocolMessage | null>(null);

  const { data: serversData } = useQuery({
    queryKey: ['inspector-servers'],
    queryFn: () => serverService.list({ pageSize: 50 }),
  });

  const { data: messages } = useQuery({
    queryKey: ['inspector-messages'],
    queryFn: () => inspectorService.listMessages(),
  });

  const servers = useMemo(() => serversData?.items ?? [], [serversData]);
  const activeServer = servers.find((s) => s.id === serverId);

  useEffect(() => {
    if (servers.length > 0 && !serverId) {
      setServerId(servers[0].id);
    }
  }, [servers, serverId]);

  useEffect(() => {
    if (messages && messages.length > 0 && !selectedMsg) {
      setSelectedMsg(messages[0]);
    }
  }, [messages, selectedMsg]);

  const supportedMethods = useMemo(() => {
    if (activeServer && supportsLifecycleInitialize(activeServer.protocolVersion)) {
      return ['initialize', ...BASE_METHODS];
    }
    return BASE_METHODS;
  }, [activeServer]);

  useEffect(() => {
    if (!supportedMethods.includes(method)) {
      setMethod('tools/list');
    }
  }, [supportedMethods, method]);

  const sendMutation = useMutation({
    mutationFn: (override?: { serverId: string; method: string; params: Record<string, unknown>; replayWriteAllowed?: boolean }) => {
      if (override) return inspectorService.sendRequest(override);
      let parsed: Record<string, unknown> = {};
      try {
        parsed = JSON.parse(paramsJson) as Record<string, unknown>;
      } catch {
        throw new Error('Invalid JSON in request params');
      }
      return inspectorService.sendRequest({
        serverId,
        method,
        params: parsed,
        replayWriteAllowed: allowWriteReplay,
        diagnosticMode,
      });
    },
    onSuccess: (msg) => {
      queryClient.invalidateQueries({ queryKey: ['inspector-messages'] });
      setSelectedMsg(msg);
      if (msg.errorObject) {
        addToast({ title: `JSON-RPC Error ${msg.errorObject.code}`, description: msg.errorObject.message, variant: 'warning' });
      } else {
        addToast({ title: `${msg.method} succeeded (${msg.durationMs}ms)`, variant: 'success' });
      }
    },
    onError: (err: Error) => addToast({ title: 'Inspector request error', description: err.message, variant: 'error' }),
  });

  const handleMethodChange = (nextMethod: string) => {
    setMethod(nextMethod);
    if (nextMethod === 'tools/call') {
      setParamsJson(JSON.stringify({ name: 'query_readonly', arguments: { sql: 'SELECT 1;' } }, null, 2));
    } else if (nextMethod === 'resources/read') {
      setParamsJson(JSON.stringify({ uri: 'postgres://prod-replica/public/schema.sql' }, null, 2));
    } else if (nextMethod === 'prompts/get') {
      setParamsJson(JSON.stringify({ name: 'incident_root_cause_triage', arguments: { service_name: 'mcp-gateway' } }, null, 2));
    } else if (nextMethod === 'initialize') {
      setParamsJson(JSON.stringify({ protocolVersion: activeServer?.protocolVersion ?? '2025-03-26', capabilities: {} }, null, 2));
    } else {
      setParamsJson('{}');
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="MCP Protocol Inspector"
        subtitle="Inspect JSON-RPC 2.0 wire messages, test protocol operations, and replay requests safely."
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Left: Request composer + Message timeline */}
        <div className="xl:col-span-5 space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>JSON-RPC Composer</CardTitle>
              <CardDescription>
                {activeServer
                  ? `${activeServer.name} · ${activeServer.transport} · v${activeServer.protocolVersion}`
                  : 'Select target MCP server'}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <Select value={serverId} onValueChange={setServerId}>
                  <SelectTrigger aria-label="Inspector Server">
                    <SelectValue placeholder="Server" />
                  </SelectTrigger>
                  <SelectContent>
                    {servers.map((s) => (
                      <SelectItem key={s.id} value={s.id}>
                        {s.name} ({s.protocolVersion})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                <Select value={method} onValueChange={handleMethodChange}>
                  <SelectTrigger aria-label="JSON-RPC Method">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {supportedMethods.map((m) => (
                      <SelectItem key={m} value={m}>
                        {m}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {activeServer && !supportsLifecycleInitialize(activeServer.protocolVersion) && (
                <div className="rounded border border-border bg-secondary/30 px-2.5 py-1.5 text-[11px] text-muted-foreground">
                  Lifecycle <code className="font-mono">initialize</code> is hidden for legacy protocol version {activeServer.protocolVersion}.
                </div>
              )}

              <JsonEditor value={paramsJson} onChange={setParamsJson} height={140} ariaLabel="JSON-RPC params" />

              <div className="flex items-center justify-between gap-2 pt-1 flex-wrap">
                <div className="flex items-center gap-3">
                  <div className="flex items-center gap-1.5">
                    <Switch id="write-replay" checked={allowWriteReplay} onCheckedChange={setAllowWriteReplay} />
                    <Label htmlFor="write-replay" className="text-[11px] text-muted-foreground">
                      Confirm write-op replay
                    </Label>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Switch id="diag-mode" checked={diagnosticMode} onCheckedChange={setDiagnosticMode} />
                    <Label htmlFor="diag-mode" className="text-[11px] text-muted-foreground">
                      Diagnostic raw payloads
                    </Label>
                  </div>
                </div>
                <Button size="sm" onClick={() => sendMutation.mutate(undefined)} disabled={sendMutation.isPending}>
                  <Send className="h-3.5 w-3.5" />
                  Send RPC
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Message Timeline</CardTitle>
              <CardDescription>Captured JSON-RPC frames</CardDescription>
            </CardHeader>
            <CardContent className="divide-y divide-border p-0 max-h-80 overflow-y-auto">
              {(messages ?? []).map((msg) => (
                <button
                  key={msg.id}
                  onClick={() => setSelectedMsg(msg)}
                  className={`w-full text-left px-4 py-2.5 text-xs transition-colors ${
                    selectedMsg?.id === msg.id ? 'bg-primary/10' : 'hover:bg-accent/50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <Badge variant={msg.errorObject ? 'destructive' : 'outline'} className="font-mono">
                        {msg.method}
                      </Badge>
                      <span className="font-mono text-[11px] text-muted-foreground">{msg.requestId}</span>
                    </div>
                    <span className="font-mono text-[11px] text-muted-foreground">{msg.statusCode} · {formatDuration(msg.durationMs)}</span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-muted-foreground">
                    <span>{msg.serverName} · {msg.transport} · {msg.protocolVersion}</span>
                    <span>{formatTimestamp(msg.timestamp)}</span>
                  </div>
                </button>
              ))}
            </CardContent>
          </Card>
        </div>

        {/* Right: Raw Request & Response Inspector */}
        <div className="xl:col-span-7">
          {selectedMsg && (
            <Card>
              <CardHeader className="flex flex-row items-start justify-between gap-3">
                <div>
                  <CardTitle className="font-mono">{selectedMsg.method} ({selectedMsg.requestId})</CardTitle>
                  <CardDescription className="mt-1">
                    {selectedMsg.serverName} · {selectedMsg.transport} · Protocol {selectedMsg.protocolVersion} · {formatDuration(selectedMsg.durationMs)}
                  </CardDescription>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    sendMutation.mutate({
                      serverId: selectedMsg.serverId,
                      method: selectedMsg.method,
                      params: (selectedMsg.requestPayload.params as Record<string, unknown>) ?? {},
                      replayWriteAllowed: allowWriteReplay,
                    })
                  }
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Replay Request
                </Button>
              </CardHeader>
              <CardContent className="space-y-4">
                {selectedMsg.isWriteOperation && !allowWriteReplay && (
                  <div className="flex items-center gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-amber-700 dark:text-amber-300">
                    <AlertTriangle className="h-4 w-4 shrink-0" />
                    Write-operation replay is restricted. Enable "Confirm write-op replay" before replaying mutating calls.
                  </div>
                )}

                {selectedMsg.errorObject && (
                  <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300 font-mono">
                    JSON-RPC Error {selectedMsg.errorObject.code}: {selectedMsg.errorObject.message}
                  </div>
                )}

                <div className="space-y-1.5">
                  <div className="text-xs font-semibold">Outbound JSON-RPC Request</div>
                  <JsonEditor value={JSON.stringify(selectedMsg.requestPayload, null, 2)} readOnly height={180} ariaLabel="Outbound JSON-RPC Request" />
                </div>

                <div className="space-y-1.5">
                  <div className="text-xs font-semibold">Inbound JSON-RPC Response</div>
                  <JsonEditor value={JSON.stringify(selectedMsg.responsePayload, null, 2)} readOnly height={240} ariaLabel="Inbound JSON-RPC Response" />
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
