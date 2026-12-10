import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Play, Search, ShieldAlert, Sparkles } from 'lucide-react';
import { serverService, toolService } from '@/services';
import { McpTool } from '@/types';
import { useDebounce, useDocumentTitle } from '@/hooks';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { buildDefaultValuesFromSchema, validatePayloadAgainstSchema } from '@/utils/schemaForm';
import { formatCompactNumber, formatDuration, formatPercent } from '@/lib/formatters';
import {
  DynamicSchemaForm,
  EmptyState,
  ErrorState,
  JsonEditor,
  OperationBadge,
  PageHeader,
  RiskBadge,
  TableSkeleton,
} from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { cn } from '@/lib/cn';

export default function ToolExplorerPage() {
  useDocumentTitle('Tool Explorer');
  const user = useAuthStore((s) => s.session?.user);
  const addToast = useUiStore((s) => s.addToast);

  const [search, setSearch] = useState('');
  const [semanticMode, setSemanticMode] = useState(false);
  const [serverFilter, setServerFilter] = useState('all');
  const [riskFilter, setRiskFilter] = useState('all');
  const [opFilter, setOpFilter] = useState('all');
  const [sortBy, setSortBy] = useState('calls');
  const [selectedTool, setSelectedTool] = useState<McpTool | null>(null);
  const [executeOpen, setExecuteOpen] = useState(false);
  const [formValues, setFormValues] = useState<Record<string, unknown>>({});
  const [execResult, setExecResult] = useState<Record<string, unknown> | null>(null);

  const debouncedSearch = useDebounce(search, 220);

  const { data: serversData } = useQuery({
    queryKey: ['servers-list-short'],
    queryFn: () => serverService.list({ pageSize: 50 }),
  });

  const { data: toolsKeyword, isLoading: loadingKeyword, isError: errKw, error: errorKw, refetch: refetchKw } = useQuery({
    queryKey: ['tools', debouncedSearch, serverFilter, riskFilter, opFilter, sortBy],
    queryFn: () =>
      toolService.list({
        search: debouncedSearch,
        serverId: serverFilter,
        riskLevel: riskFilter,
        operationType: opFilter,
        sortBy,
      }),
    enabled: !semanticMode,
  });

  const { data: semanticRes, isLoading: loadingSem, isError: errSem, error: errorSem, refetch: refetchSem } = useQuery({
    queryKey: ['tools-semantic', debouncedSearch, serverFilter, riskFilter, opFilter],
    queryFn: () =>
      toolService.semanticSearch({
        query: debouncedSearch,
        mode: 'hybrid',
        topK: 25,
        serverId: serverFilter,
        riskLevel: riskFilter,
        operationType: opFilter,
      }),
    enabled: semanticMode,
  });

  const semanticHitById = new Map((semanticRes?.hits ?? []).map((h) => [h.tool.id, h]));
  const tools = semanticMode ? (semanticRes?.hits ?? []).map((h) => h.tool) : toolsKeyword;
  const isLoading = semanticMode ? loadingSem : loadingKeyword;
  const isError = semanticMode ? errSem : errKw;
  const error = semanticMode ? errorSem : errorKw;
  const refetch = semanticMode ? refetchSem : refetchKw;

  useEffect(() => {
    if (tools && tools.length > 0 && (!selectedTool || !tools.some((t) => t.id === selectedTool.id))) {
      setSelectedTool(tools[0]);
    }
  }, [tools, selectedTool]);

  const executeMutation = useMutation({
    mutationFn: () => {
      if (!selectedTool) throw new Error('No tool selected');
      const validationErrors = validatePayloadAgainstSchema(formValues, selectedTool.inputSchema);
      if (validationErrors.length > 0) {
        throw new Error(validationErrors[0]);
      }
      return toolService.execute({
        serverId: selectedTool.serverId,
        toolId: selectedTool.id,
        arguments: formValues,
        source: 'playground',
        actorName: user?.name,
        actorRole: user?.role,
      });
    },
    onSuccess: (res) => {
      setExecResult(res as unknown as Record<string, unknown>);
      if (res.approvalCreated) {
        addToast({
          title: `Approval required (${res.approvalCreated.id})`,
          description: 'Execution paused pending operator review.',
          variant: 'warning',
        });
      } else if (res.execution.status === 'error') {
        addToast({ title: 'Tool execution failed', description: res.execution.errorMessage, variant: 'error' });
      } else {
        addToast({ title: `Executed ${selectedTool?.name}`, variant: 'success' });
      }
    },
    onError: (err: Error) => addToast({ title: 'Validation / Execution error', description: err.message, variant: 'error' }),
  });

  const openExecuteModal = (tool: McpTool) => {
    setFormValues(buildDefaultValuesFromSchema(tool.inputSchema));
    setExecResult(null);
    setExecuteOpen(true);
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Tool Explorer"
        subtitle="Centralized catalog of MCP tools discovered across connected servers, schemas, and risk metadata."
        actions={
          <Button
            variant={semanticMode ? 'default' : 'outline'}
            size="sm"
            onClick={() => setSemanticMode((v) => !v)}
          >
            <Sparkles className="h-3.5 w-3.5" />
            {semanticMode ? 'RAG Hybrid Search: On' : 'RAG Hybrid Search'}
          </Button>
        }
      />

      {/* Search and Filters */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={
              semanticMode
                ? 'Describe capability intent (e.g. "find error logs or inspect postgres tables")...'
                : 'Search tool name, namespaced ID, or tag...'
            }
            className="pl-8"
          />
        </div>

        <Select value={serverFilter} onValueChange={setServerFilter}>
          <SelectTrigger className="w-40" aria-label="Filter by server">
            <SelectValue placeholder="Server" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Servers</SelectItem>
            {(serversData?.items ?? []).map((s) => (
              <SelectItem key={s.id} value={s.id}>
                {s.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={riskFilter} onValueChange={setRiskFilter}>
          <SelectTrigger className="w-32" aria-label="Filter by risk">
            <SelectValue placeholder="Risk" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Risks</SelectItem>
            <SelectItem value="low">Low</SelectItem>
            <SelectItem value="medium">Medium</SelectItem>
            <SelectItem value="high">High</SelectItem>
            <SelectItem value="critical">Critical</SelectItem>
          </SelectContent>
        </Select>

        <Select value={opFilter} onValueChange={setOpFilter}>
          <SelectTrigger className="w-36" aria-label="Filter by operation">
            <SelectValue placeholder="Operation" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Ops</SelectItem>
            <SelectItem value="read">Read</SelectItem>
            <SelectItem value="write">Write</SelectItem>
            <SelectItem value="destructive">Destructive</SelectItem>
          </SelectContent>
        </Select>

        <Select value={sortBy} onValueChange={setSortBy}>
          <SelectTrigger className="w-36" aria-label="Sort tools">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="calls">Most Called</SelectItem>
            <SelectItem value="latency">Lowest Latency</SelectItem>
            <SelectItem value="name">Name (A-Z)</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {isLoading ? (
        <TableSkeleton rows={6} cols={4} />
      ) : isError ? (
        <ErrorState message={error instanceof Error ? error.message : 'Failed to load tools'} onRetry={() => refetch()} />
      ) : !tools || tools.length === 0 ? (
        <EmptyState title="No tools match your query" />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left catalog */}
          <div className="lg:col-span-5 space-y-2 max-h-[70vh] overflow-y-auto pr-1">
            {tools.map((tool) => {
              const active = selectedTool?.id === tool.id;
              const hit = semanticMode ? semanticHitById.get(tool.id) : undefined;
              return (
                <button
                  key={tool.id}
                  onClick={() => setSelectedTool(tool)}
                  className={cn(
                    'w-full text-left rounded-lg border p-3 transition-colors',
                    active
                      ? 'border-primary/50 bg-primary/10'
                      : 'border-border bg-card hover:bg-accent/50',
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-foreground truncate">
                      {tool.namespacedId}
                    </span>
                    <div className="flex items-center gap-1.5">
                      {hit && (
                        <Badge variant="outline" className="font-mono text-[10px]">
                          {(hit.score * 100).toFixed(0)}% match
                        </Badge>
                      )}
                      <RiskBadge risk={tool.riskLevel} />
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground line-clamp-2">{tool.description}</p>
                  <div className="mt-2 flex items-center justify-between text-[11px] text-muted-foreground">
                    <span>{tool.serverName}</span>
                    <span className="font-mono">
                      {hit ? `sem ${hit.semanticScore.toFixed(2)} · lex ${hit.lexicalScore.toFixed(2)}` : `${formatDuration(tool.avgLatencyMs)} · ${formatCompactNumber(tool.totalCalls24h)} calls`}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Right detail panel */}
          <div className="lg:col-span-7">
            {selectedTool && (
              <Card>
                <CardHeader className="flex flex-row items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <CardTitle className="font-mono">{selectedTool.namespacedId}</CardTitle>
                      <OperationBadge operation={selectedTool.operationType} />
                      <RiskBadge risk={selectedTool.riskLevel} />
                      {selectedTool.requiresApproval && (
                        <Badge variant="warning">
                          <ShieldAlert className="h-3 w-3" />
                          Approval Required
                        </Badge>
                      )}
                      {selectedTool.schemaDriftDetected && (
                        <Badge variant="destructive">Schema Drift Detected</Badge>
                      )}
                    </div>
                    <CardDescription>{selectedTool.description}</CardDescription>
                  </div>
                  <Button size="sm" onClick={() => openExecuteModal(selectedTool)}>
                    <Play className="h-3.5 w-3.5" />
                    Execute Tool
                  </Button>
                </CardHeader>
                <CardContent className="space-y-4 text-xs">
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 rounded-md border border-border bg-secondary/20 p-3">
                    <div>
                      <div className="text-[11px] text-muted-foreground">Source Server</div>
                      <div className="font-medium mt-0.5">{selectedTool.serverName}</div>
                    </div>
                    <div>
                      <div className="text-[11px] text-muted-foreground">Avg Latency</div>
                      <div className="font-mono font-medium mt-0.5">{formatDuration(selectedTool.avgLatencyMs)}</div>
                    </div>
                    <div>
                      <div className="text-[11px] text-muted-foreground">24h Usage</div>
                      <div className="font-mono font-medium mt-0.5">{formatCompactNumber(selectedTool.totalCalls24h)}</div>
                    </div>
                    <div>
                      <div className="text-[11px] text-muted-foreground">Success Rate</div>
                      <div className="font-mono font-medium mt-0.5">{formatPercent(selectedTool.successRate)}</div>
                    </div>
                  </div>

                  <div>
                    <div className="font-semibold mb-1.5">Required Permissions & Annotations</div>
                    <div className="flex flex-wrap gap-1.5">
                      {selectedTool.requiredPermissions.map((p) => (
                        <Badge key={p} variant="outline" className="font-mono">{p}</Badge>
                      ))}
                      {Object.entries(selectedTool.annotations).map(([k, v]) => (
                        <Badge key={k} variant="secondary" className="font-mono">
                          {k}: {String(v)}
                        </Badge>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="font-semibold">Input JSON Schema</div>
                    <JsonEditor
                      value={JSON.stringify(selectedTool.inputSchema, null, 2)}
                      readOnly
                      height={180}
                      ariaLabel="Tool input JSON schema"
                    />
                  </div>

                  {selectedTool.outputSchema && (
                    <div className="space-y-1.5">
                      <div className="font-semibold">Output JSON Schema</div>
                      <JsonEditor
                        value={JSON.stringify(selectedTool.outputSchema, null, 2)}
                        readOnly
                        height={140}
                        ariaLabel="Tool output JSON schema"
                      />
                    </div>
                  )}
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      )}

      {/* Dynamic Execute Tool Modal */}
      <Dialog open={executeOpen} onOpenChange={setExecuteOpen}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="font-mono">Execute {selectedTool?.namespacedId}</DialogTitle>
            <DialogDescription>
              {selectedTool?.requiresApproval
                ? 'This tool is flagged as approval-gated. Submitting will stage an approval request.'
                : 'Generated dynamically from the tool input JSON Schema.'}
            </DialogDescription>
          </DialogHeader>

          {selectedTool && (
            <div className="space-y-4">
              <DynamicSchemaForm schema={selectedTool.inputSchema} value={formValues} onChange={setFormValues} />
              {execResult && (
                <div className="space-y-1.5">
                  <div className="text-xs font-semibold">Execution Result</div>
                  <JsonEditor value={JSON.stringify(execResult, null, 2)} readOnly height={170} ariaLabel="Execution result" />
                </div>
              )}
            </div>
          )}

          <DialogFooter>
            <Button variant="outline" onClick={() => setExecuteOpen(false)}>
              Close
            </Button>
            <Button onClick={() => executeMutation.mutate()} disabled={executeMutation.isPending}>
              <Play className="h-3.5 w-3.5" />
              {executeMutation.isPending ? 'Running...' : 'Run Tool'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
