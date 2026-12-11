import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bot, CheckCircle2, Clock, Plus, Send, ShieldAlert } from 'lucide-react';
import { assistantService, serverService, settingsService } from '@/services';
import { AssistantConversation, AssistantExecutionMode } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { formatDuration, formatRelativeTime } from '@/lib/formatters';
import { OperationBadge, PageHeader } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

const SUGGESTED_PROMPTS = [
  'Check recent ERROR logs for mcp-gateway and summarize pod health.',
  'Inspect PostgreSQL public schema tables and suggest index checks.',
  'Diagnose latency spike and stage a rolling restart for mcp-gateway-worker.',
];

export default function AIAssistantPage() {
  useDocumentTitle('AI Assistant');
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);

  const [activeConvId, setActiveConvId] = useState<string>('');
  const [prompt, setPrompt] = useState('');
  const [mode, setMode] = useState<AssistantExecutionMode>('supervised_write');
  const [selectedServerIds, setSelectedServerIds] = useState<string[]>([]);
  const [selectedProviderId, setSelectedProviderId] = useState<string>('auto');

  const { data: conversations } = useQuery({
    queryKey: ['assistant-conversations'],
    queryFn: () => assistantService.listConversations(),
  });

  const { data: settingsOverview } = useQuery({
    queryKey: ['assistant-providers'],
    queryFn: () => settingsService.getAll(),
  });

  const { data: serversData } = useQuery({
    queryKey: ['assistant-servers'],
    queryFn: () => serverService.list({ pageSize: 50 }),
  });

  useEffect(() => {
    if (conversations && conversations.length > 0 && !activeConvId) {
      setActiveConvId(conversations[0].id);
      setMode(conversations[0].mode);
      setSelectedServerIds(conversations[0].selectedServerIds);
    }
  }, [conversations, activeConvId]);

  const activeConversation: AssistantConversation | undefined = (conversations ?? []).find((c) => c.id === activeConvId);

  const sendMutation = useMutation({
    mutationFn: (text: string) =>
      assistantService.sendMessage({
        conversationId: activeConvId || undefined,
        prompt: text,
        mode,
        selectedServerIds,
        providerId: selectedProviderId !== 'auto' ? selectedProviderId : undefined,
      }),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['assistant-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['approvals'] });
      setActiveConvId(updated.id);
      setPrompt('');
    },
    onError: (err: Error) => addToast({ title: 'Assistant error', description: err.message, variant: 'error' }),
  });

  const toggleServer = (id: string) => {
    setSelectedServerIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim() || sendMutation.isPending) return;
    sendMutation.mutate(prompt.trim());
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="AI Assistant & Orchestrator"
        subtitle="LangGraph multi-agent orchestration backed by Qdrant hybrid tool discovery and policy-enforced MCP execution."
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setActiveConvId('');
            }}
          >
            <Plus className="h-3.5 w-3.5" />
            New Conversation
          </Button>
        }
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left sidebar: Conversations + Scope */}
        <div className="lg:col-span-3 space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Conversations</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1.5">
              {(conversations ?? []).map((conv) => (
                <button
                  key={conv.id}
                  onClick={() => {
                    setActiveConvId(conv.id);
                    setMode(conv.mode);
                    setSelectedServerIds(conv.selectedServerIds);
                  }}
                  className={`w-full text-left rounded-md border px-2.5 py-2 text-xs transition-colors ${
                    conv.id === activeConvId ? 'border-primary/50 bg-primary/10' : 'border-border hover:bg-accent/50'
                  }`}
                >
                  <div className="font-medium truncate">{conv.title}</div>
                  <div className="text-[10px] text-muted-foreground mt-0.5">{formatRelativeTime(conv.updatedAt)}</div>
                </button>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Execution Scope</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-muted-foreground">Execution Mode</label>
                <Select value={mode} onValueChange={(v) => setMode(v as AssistantExecutionMode)}>
                  <SelectTrigger aria-label="Execution Mode">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="plan_only">Plan Only (No Calls)</SelectItem>
                    <SelectItem value="read_only_auto">Read-Only Auto</SelectItem>
                    <SelectItem value="supervised_write">Supervised Write (Approval)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <label className="text-[11px] font-medium text-muted-foreground">Model Provider</label>
                <Select value={selectedProviderId} onValueChange={setSelectedProviderId}>
                  <SelectTrigger aria-label="Model Provider">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="auto">Workspace Default / Deterministic</SelectItem>
                    {(settingsOverview?.modelProviders ?? []).map((mp) => (
                      <SelectItem key={mp.id} value={mp.name}>
                        {mp.name} ({mp.modelId})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <div className="text-[11px] font-medium text-muted-foreground">Allowed MCP Servers</div>
                {(serversData?.items ?? []).map((srv) => (
                  <label key={srv.id} className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={selectedServerIds.includes(srv.id)}
                      onChange={() => toggleServer(srv.id)}
                      className="rounded border-border accent-primary"
                    />
                    <span className="truncate">{srv.name}</span>
                  </label>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Main Chat & Execution Stages */}
        <div className="lg:col-span-9 flex flex-col gap-4">
          <Card className="flex-1">
            <CardContent className="p-4 space-y-4 max-h-[62vh] overflow-y-auto">
              {!activeConversation || activeConversation.messages.length === 0 ? (
                <div className="py-10 text-center space-y-4">
                  <Bot className="mx-auto h-7 w-7 text-primary" />
                  <div>
                    <p className="text-sm font-medium">Describe an infrastructure or data task</p>
                    <p className="text-xs text-muted-foreground mt-1">
                      The LangGraph orchestrator discovers authorized tools via Qdrant RAG, validates JSON schemas, and pauses writes for human approval.
                    </p>
                  </div>
                  <div className="flex flex-wrap justify-center gap-2">
                    {SUGGESTED_PROMPTS.map((s) => (
                      <button
                        key={s}
                        onClick={() => sendMutation.mutate(s)}
                        className="rounded-md border border-border bg-secondary/40 px-3 py-1.5 text-xs hover:bg-accent transition-colors text-left"
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                activeConversation.messages.map((msg) => (
                  <div key={msg.id} className={`space-y-2.5 ${msg.role === 'user' ? 'ml-auto max-w-2xl' : ''}`}>
                    <div
                      className={`rounded-lg border p-3.5 text-xs ${
                        msg.role === 'user'
                          ? 'border-primary/30 bg-primary/10 text-foreground'
                          : 'border-border bg-secondary/20 text-foreground'
                      }`}
                    >
                      <div className="mb-1 flex items-center justify-between text-[11px] text-muted-foreground">
                        <span className="font-semibold uppercase">{msg.role === 'user' ? 'Operator' : 'Nexus Assistant'}</span>
                        <span>{formatRelativeTime(msg.timestamp)}</span>
                      </div>
                      <p className="leading-relaxed">{msg.content}</p>

                      {msg.stages && (
                        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
                          {msg.stages.map((st) => (
                            <div key={st.stage} className="rounded border border-border bg-card p-2">
                              <div className="flex items-center justify-between gap-1 text-[11px] font-semibold">
                                <span>{st.stage}</span>
                                {st.status === 'completed' ? (
                                  <CheckCircle2 className="h-3 w-3 text-emerald-400" />
                                ) : (
                                  <Clock className="h-3 w-3 text-amber-400" />
                                )}
                              </div>
                              <p className="mt-1 text-[10px] text-muted-foreground">{st.summary}</p>
                              {st.durationMs ? (
                                <span className="mt-1 block font-mono text-[10px] text-muted-foreground">
                                  {formatDuration(st.durationMs)}
                                </span>
                              ) : null}
                            </div>
                          ))}
                        </div>
                      )}

                      {msg.plan && msg.plan.length > 0 && (
                        <div className="mt-3 rounded border border-border bg-card p-2.5">
                          <div className="text-[11px] font-semibold mb-1">Generated Execution Plan</div>
                          <ol className="list-decimal pl-4 space-y-0.5 text-[11px] text-muted-foreground">
                            {msg.plan.map((step) => (
                              <li key={step}>{step}</li>
                            ))}
                          </ol>
                        </div>
                      )}

                      {msg.selectedTools && msg.selectedTools.length > 0 && (
                        <div className="mt-2.5 flex flex-wrap gap-1.5">
                          {msg.selectedTools.map((t, i) =>
                            typeof t === 'string' ? (
                              <Badge key={i} variant="outline" className="font-mono text-[10px]">
                                {t}
                              </Badge>
                            ) : (
                              <div key={i} className="inline-flex items-center gap-1.5 rounded border border-border bg-card px-2 py-1 text-[11px]">
                                <span className="font-mono">{t.serverName}.{t.toolName}</span>
                                <OperationBadge operation={t.operationType} />
                                <Badge variant={t.status === 'completed' ? 'success' : t.status === 'awaiting_approval' ? 'warning' : 'destructive'}>
                                  {t.status}
                                </Badge>
                              </div>
                            ),
                          )}
                        </div>
                      )}

                      {msg.executionResults && msg.executionResults.length > 0 && (
                        <div className="mt-3 space-y-2">
                          {msg.executionResults.map((er, idx) => (
                            <div key={idx} className="rounded border border-border bg-card p-2.5">
                              <div className="flex items-center justify-between text-[11px]">
                                <span className="font-mono font-semibold">
                                  {er.server_name} · {er.tool_name}
                                </span>
                                <div className="flex items-center gap-1.5">
                                  {er.execution_id && (
                                    <span className="font-mono text-[10px] text-muted-foreground">
                                      exec:{er.execution_id.slice(0, 8)}
                                    </span>
                                  )}
                                  <Badge variant={er.status === 'succeeded' ? 'success' : er.status === 'awaiting_approval' ? 'warning' : 'destructive'}>
                                    {er.status}
                                  </Badge>
                                </div>
                              </div>
                              {er.output_summary && (
                                <p className="mt-1 font-mono text-[10px] text-muted-foreground break-words">
                                  {er.output_summary}
                                </p>
                              )}
                            </div>
                          ))}
                        </div>
                      )}

                      {msg.pendingApprovalId && !msg.approvalRequired && (
                        <div className="mt-3 flex items-center justify-between gap-2 rounded border border-amber-500/40 bg-amber-500/10 p-2.5 text-xs">
                          <div className="flex items-center gap-2 text-amber-700 dark:text-amber-300">
                            <ShieldAlert className="h-4 w-4 shrink-0" />
                            <span>Execution suspended awaiting Approval {msg.pendingApprovalId.slice(0, 8)}</span>
                          </div>
                          <Link to="/approvals" className="text-xs font-medium text-primary hover:underline shrink-0">
                            Review Approval
                          </Link>
                        </div>
                      )}

                      {msg.structuredResults && msg.structuredResults.length > 0 && (
                        <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
                          {msg.structuredResults.map((res) => (
                            <div key={res.title} className="rounded border border-border bg-card p-2.5">
                              <div className="font-mono text-[11px] font-semibold mb-1">{res.title}</div>
                              <pre className="font-mono text-[10px] text-muted-foreground overflow-x-auto">
                                {JSON.stringify(res.data, null, 2)}
                              </pre>
                            </div>
                          ))}
                        </div>
                      )}

                      {msg.approvalRequired && (
                        <div className="mt-3 flex items-center justify-between gap-2 rounded border border-amber-500/40 bg-amber-500/10 p-2.5 text-xs">
                          <div className="flex items-center gap-2 text-amber-700 dark:text-amber-300">
                            <ShieldAlert className="h-4 w-4 shrink-0" />
                            <span>
                              Approval Required ({msg.approvalRequired.approvalId}): {msg.approvalRequired.actionSummary}
                            </span>
                          </div>
                          <Link to="/approvals" className="text-xs font-medium text-primary hover:underline shrink-0">
                            Review Approval
                          </Link>
                        </div>
                      )}

                      {msg.decisionSummary && (
                        <div className="mt-2.5 text-[11px] text-muted-foreground">
                          <span className="font-semibold text-foreground">Decision Summary:</span> {msg.decisionSummary}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <form onSubmit={handleSend} className="flex items-center gap-2">
            <Input
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="Ask AI Assistant to inspect servers, query metrics, or prepare a gated change..."
              className="h-9"
            />
            <Button type="submit" disabled={sendMutation.isPending || !prompt.trim()}>
              <Send className="h-3.5 w-3.5" />
              {sendMutation.isPending ? 'Thinking...' : 'Send'}
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
