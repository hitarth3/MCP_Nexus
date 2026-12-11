import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  addEdge,
  Background,
  Connection,
  Controls,
  Edge,
  MiniMap,
  Node,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import {
  CheckCircle2,
  Download,
  Play,
  Plus,
  Save,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import { serverService, toolService, workflowService } from '@/services';
import { WorkflowDefinition, WorkflowNodeData, WorkflowNodeKind } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { formatDuration, formatRelativeTime } from '@/lib/formatters';
import { PageHeader } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { NexusFlowNode } from '@/features/workflows/NexusFlowNode';

const NODE_LIBRARY: Array<{ kind: WorkflowNodeKind; label: string; description: string }> = [
  { kind: 'trigger', label: 'Trigger', description: 'Webhook, cron, or manual trigger' },
  { kind: 'mcp_tool', label: 'MCP Tool', description: 'Invoke a discovered MCP tool' },
  { kind: 'resource_reader', label: 'Resource Reader', description: 'Read MCP URI resource' },
  { kind: 'condition', label: 'Condition', description: 'Branch on expression' },
  { kind: 'ai_agent', label: 'AI Agent', description: 'Reasoning & synthesis step' },
  { kind: 'parallel', label: 'Parallel Execution', description: 'Fan-out concurrent steps' },
  { kind: 'approval', label: 'Approval Gate', description: 'Require human sign-off' },
  { kind: 'transform', label: 'Data Transform', description: 'Map or filter JSON payload' },
  { kind: 'output', label: 'Output', description: 'Return or emit final result' },
];

const nodeTypes = { nexusNode: NexusFlowNode };

export default function WorkflowBuilderPage() {
  useDocumentTitle('Workflow Builder');
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string>('');
  const [workflowName, setWorkflowName] = useState('');
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<WorkflowNodeData>>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const { data: wfData } = useQuery({
    queryKey: ['workflows'],
    queryFn: () => workflowService.list(),
  });

  const { data: serversData } = useQuery({
    queryKey: ['wf-servers'],
    queryFn: () => serverService.list({ pageSize: 50 }),
  });

  const { data: tools } = useQuery({
    queryKey: ['wf-tools'],
    queryFn: () => toolService.list(),
  });

  const workflows = useMemo(() => wfData?.workflows ?? [], [wfData]);
  const runs = wfData?.runs ?? [];
  const servers = serversData?.items ?? [];

  useEffect(() => {
    if (workflows.length > 0 && !selectedWorkflowId) {
      const first = workflows[0];
      setSelectedWorkflowId(first.id);
      setWorkflowName(first.name);
      setNodes(first.nodes as Node<WorkflowNodeData>[]);
      setEdges(first.edges as Edge[]);
    }
  }, [workflows, selectedWorkflowId, setNodes, setEdges]);

  const loadWorkflow = (wf: WorkflowDefinition) => {
    setSelectedWorkflowId(wf.id);
    setWorkflowName(wf.name);
    setNodes(wf.nodes as Node<WorkflowNodeData>[]);
    setEdges(wf.edges as Edge[]);
    setSelectedNodeId(null);
  };

  const isValidConnection = useCallback(
    (conn: Edge | Connection) => {
      if (!conn.source || !conn.target) return false;
      if (conn.source === conn.target) return false;
      const duplicate = edges.some((e) => e.source === conn.source && e.target === conn.target);
      return !duplicate;
    },
    [edges],
  );

  const onConnect = useCallback(
    (params: Connection) => {
      if (!isValidConnection(params)) {
        addToast({ title: 'Invalid connection', description: 'Self-loops and duplicate edges are blocked.', variant: 'warning' });
        return;
      }
      setEdges((eds) => addEdge({ ...params, id: `e-${Date.now()}` }, eds));
    },
    [isValidConnection, setEdges, addToast],
  );

  const addNode = useCallback(
    (kind: WorkflowNodeKind, pos?: { x: number; y: number }) => {
      const meta = NODE_LIBRARY.find((n) => n.kind === kind)!;
      const id = `n-${Date.now()}`;
      setNodes((nds) => {
        const newNode: Node<WorkflowNodeData> = {
          id,
          type: 'nexusNode',
          position: pos ?? { x: 180 + (nds.length % 4) * 120, y: 100 + (nds.length % 3) * 90 },
          data: {
            label: meta.label,
            kind,
            description: meta.description,
          },
        };
        return [...nds, newNode];
      });
      setSelectedNodeId(id);
    },
    [setNodes],
  );

  const onDrop = useCallback(
    (event: React.DragEvent) => {
      event.preventDefault();
      const kind = event.dataTransfer.getData('application/nexus-node-kind') as WorkflowNodeKind;
      if (!kind) return;
      const bounds = event.currentTarget.getBoundingClientRect();
      addNode(kind, { x: event.clientX - bounds.left - 80, y: event.clientY - bounds.top - 25 });
    },
    [addNode],
  );

  const selectedNode = useMemo(() => nodes.find((n) => n.id === selectedNodeId) ?? null, [nodes, selectedNodeId]);

  const updateSelectedNodeData = (patch: Partial<WorkflowNodeData>) => {
    if (!selectedNodeId) return;
    setNodes((nds) =>
      nds.map((n) => (n.id === selectedNodeId ? { ...n, data: { ...n.data, ...patch } } : n)),
    );
  };

  const { data: examples } = useQuery({
    queryKey: ['workflow-examples'],
    queryFn: () => workflowService.getExamples(),
  });

  const validateWorkflow = async (): Promise<string[]> => {
    const localIssues: string[] = [];
    if (!nodes.some((n) => n.data.kind === 'trigger')) localIssues.push('Missing a Trigger node');
    if (!nodes.some((n) => n.data.kind === 'output')) localIssues.push('Missing an Output node');
    if (localIssues.length > 0) return localIssues;
    try {
      const serverCheck = await workflowService.validate(
        nodes.map((n) => ({ id: n.id, type: 'nexusNode', position: n.position, data: n.data })),
        edges.map((e) => ({ id: e.id, source: e.source, target: e.target, label: typeof e.label === 'string' ? e.label : undefined })),
      );
      return serverCheck.valid ? [] : serverCheck.errors;
    } catch {
      return [];
    }
  };

  const saveMutation = useMutation({
    mutationFn: () => {
      const existing = workflows.find((w) => w.id === selectedWorkflowId);
      const payload: WorkflowDefinition = {
        id: selectedWorkflowId || '',
        name: workflowName || 'Untitled Workflow',
        description: existing?.description ?? 'Visual MCP orchestration workflow',
        status: existing?.status ?? 'draft',
        version: existing?.version ?? '0.1.0',
        updatedAt: new Date().toISOString(),
        updatedBy: 'Operator',
        nodes: nodes.map((n) => ({ id: n.id, type: 'nexusNode', position: n.position, data: n.data })),
        edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, label: typeof e.label === 'string' ? e.label : undefined })),
      };
      return workflowService.save(payload);
    },
    onSuccess: (saved) => {
      setSelectedWorkflowId(saved.id);
      queryClient.invalidateQueries({ queryKey: ['workflows'] });
      addToast({ title: 'Workflow saved', variant: 'success' });
    },
  });

  const runMutation = useMutation({
    mutationFn: async () => {
      const issues = await validateWorkflow();
      if (issues.length > 0) throw new Error(issues[0]);
      const saved = await saveMutation.mutateAsync();
      return workflowService.run(saved.id);
    },
    onSuccess: (run) => {
      queryClient.invalidateQueries({ queryKey: ['workflows'] });
      addToast({
        title: `Workflow run ${run.id.slice(0, 8)}: ${run.status}`,
        description: `${run.steps.length} steps evaluated by DAG execution engine.`,
        variant: run.status === 'awaiting_approval' ? 'warning' : run.status === 'failed' ? 'error' : 'success',
      });
    },
    onError: (err: Error) => addToast({ title: 'Workflow execution error', description: err.message, variant: 'error' }),
  });

  const cancelRunMutation = useMutation({
    mutationFn: (runId: string) => workflowService.cancelRun(runId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workflows'] });
      addToast({ title: 'Workflow run cancelled', variant: 'default' });
    },
  });

  const handleExportJson = () => {
    const data = JSON.stringify({ name: workflowName, nodes, edges }, null, 2);
    const blob = new Blob([data], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${workflowName.toLowerCase().replace(/\s+/g, '-') || 'workflow'}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImportJson = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result));
        if (Array.isArray(parsed.nodes) && Array.isArray(parsed.edges)) {
          setNodes(parsed.nodes);
          setEdges(parsed.edges);
          if (parsed.name) setWorkflowName(parsed.name);
          addToast({ title: 'Workflow JSON imported', variant: 'success' });
        }
      } catch {
        addToast({ title: 'Invalid workflow JSON file', variant: 'error' });
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  const serverTools = (tools ?? []).filter((t) => !selectedNode?.data.serverId || t.serverId === selectedNode.data.serverId);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Workflow Builder"
        subtitle="Design multi-step MCP orchestration pipelines with approval gates and dynamic tool bindings."
        actions={
          <>
            <Select
              value={selectedWorkflowId}
              onValueChange={(id) => {
                const found = workflows.find((w) => w.id === id);
                if (found) loadWorkflow(found);
              }}
            >
              <SelectTrigger className="w-60" aria-label="Select workflow">
                <SelectValue placeholder="Choose workflow" />
              </SelectTrigger>
              <SelectContent>
                {workflows.map((w) => (
                  <SelectItem key={w.id} value={w.id}>
                    {w.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select
              value=""
              onValueChange={(idx) => {
                const tpl = (examples ?? [])[Number(idx)];
                if (tpl) {
                  setSelectedWorkflowId('');
                  setWorkflowName(tpl.name);
                  setNodes(tpl.nodes as Node<WorkflowNodeData>[]);
                  setEdges(tpl.edges);
                  addToast({ title: `Loaded template: ${tpl.name}`, variant: 'default' });
                }
              }}
            >
              <SelectTrigger className="w-44" aria-label="Load template">
                <SelectValue placeholder="Load Template..." />
              </SelectTrigger>
              <SelectContent>
                {(examples ?? []).map((ex, i) => (
                  <SelectItem key={ex.name} value={String(i)}>
                    {ex.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              variant="outline"
              size="sm"
              onClick={async () => {
                const issues = await validateWorkflow();
                addToast({
                  title: issues.length === 0 ? 'Workflow DAG valid' : 'Validation errors',
                  description: issues.length === 0 ? 'No cycles or invalid references detected.' : issues.join(' · '),
                  variant: issues.length === 0 ? 'success' : 'warning',
                });
              }}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Validate
            </Button>
            <Button variant="outline" size="sm" onClick={handleExportJson}>
              <Download className="h-3.5 w-3.5" />
              Export
            </Button>
            <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()}>
              <Upload className="h-3.5 w-3.5" />
              Import
            </Button>
            <input ref={fileInputRef} type="file" accept=".json" className="hidden" onChange={handleImportJson} />
            <Button variant="outline" size="sm" onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}>
              <Save className="h-3.5 w-3.5" />
              Save Draft
            </Button>
            <Button size="sm" onClick={() => runMutation.mutate()} disabled={runMutation.isPending}>
              <Play className="h-3.5 w-3.5" />
              {runMutation.isPending ? 'Running...' : 'Run Workflow'}
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Node Library */}
        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Node Library</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5">
            {NODE_LIBRARY.map((item) => (
              <div
                key={item.kind}
                draggable
                onDragStart={(e) => e.dataTransfer.setData('application/nexus-node-kind', item.kind)}
                onClick={() => addNode(item.kind)}
                className="flex cursor-grab items-center justify-between rounded-md border border-border bg-secondary/30 px-2.5 py-2 text-xs hover:border-primary/40 hover:bg-accent transition-colors"
                title="Drag onto canvas or click to add"
              >
                <div>
                  <div className="font-medium text-foreground">{item.label}</div>
                  <div className="text-[10px] text-muted-foreground">{item.description}</div>
                </div>
                <Plus className="h-3 w-3 text-muted-foreground shrink-0" />
              </div>
            ))}
          </CardContent>
        </Card>

        {/* React Flow Canvas */}
        <div
          className="xl:col-span-7 h-[520px] rounded-lg border border-border bg-card overflow-hidden"
          onDragOver={(e) => e.preventDefault()}
          onDrop={onDrop}
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_, node) => setSelectedNodeId(node.id)}
            nodeTypes={nodeTypes}
            fitView
          >
            <Background gap={16} size={1} />
            <Controls />
            <MiniMap pannable zoomable />
          </ReactFlow>
        </div>

        {/* Node Config Panel */}
        <Card className="xl:col-span-3">
          <CardHeader>
            <CardTitle>Node Configuration</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-1">
              <Label htmlFor="wf-title">Workflow Name</Label>
              <Input id="wf-title" value={workflowName} onChange={(e) => setWorkflowName(e.target.value)} />
            </div>

            {!selectedNode ? (
              <div className="rounded-md border border-dashed border-border p-4 text-center text-muted-foreground">
                Select a node on the canvas to edit its configuration.
              </div>
            ) : (
              <div className="space-y-3 border-t border-border pt-3">
                <div className="flex items-center justify-between">
                  <Badge variant="outline" className="font-mono">{selectedNode.data.kind}</Badge>
                  <span className="font-mono text-[10px] text-muted-foreground">{selectedNode.id}</span>
                </div>

                <div className="space-y-1">
                  <Label htmlFor="node-label">Node Label</Label>
                  <Input
                    id="node-label"
                    value={selectedNode.data.label}
                    onChange={(e) => updateSelectedNodeData({ label: e.target.value })}
                  />
                </div>

                {selectedNode.data.kind === 'mcp_tool' && (
                  <>
                    <div className="space-y-1">
                      <Label>MCP Server</Label>
                      <Select
                        value={selectedNode.data.serverId ?? ''}
                        onValueChange={(serverId) => updateSelectedNodeData({ serverId, toolId: '', toolName: '' })}
                      >
                        <SelectTrigger aria-label="Node MCP Server">
                          <SelectValue placeholder="Select server" />
                        </SelectTrigger>
                        <SelectContent>
                          {servers.map((s) => (
                            <SelectItem key={s.id} value={s.id}>
                              {s.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-1">
                      <Label>Discovered Tool</Label>
                      <Select
                        value={selectedNode.data.toolId ?? ''}
                        onValueChange={(toolId) => {
                          const t = (tools ?? []).find((x) => x.id === toolId);
                          updateSelectedNodeData({ toolId, toolName: t?.name ?? '' });
                        }}
                      >
                        <SelectTrigger aria-label="Node MCP Tool">
                          <SelectValue placeholder="Select tool" />
                        </SelectTrigger>
                        <SelectContent>
                          {serverTools.map((t) => (
                            <SelectItem key={t.id} value={t.id}>
                              {t.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  </>
                )}

                {selectedNode.data.kind === 'condition' && (
                  <div className="space-y-1">
                    <Label htmlFor="node-cond">Condition Expression</Label>
                    <Input
                      id="node-cond"
                      className="font-mono"
                      value={selectedNode.data.conditionExpr ?? ''}
                      onChange={(e) => updateSelectedNodeData({ conditionExpr: e.target.value })}
                    />
                  </div>
                )}

                {selectedNode.data.kind === 'ai_agent' && (
                  <div className="space-y-1">
                    <Label htmlFor="node-prompt">Agent Instruction</Label>
                    <Textarea
                      id="node-prompt"
                      value={selectedNode.data.agentPrompt ?? ''}
                      onChange={(e) => updateSelectedNodeData({ agentPrompt: e.target.value })}
                    />
                  </div>
                )}

                {selectedNode.data.kind === 'approval' && (
                  <div className="space-y-1">
                    <Label htmlFor="node-role">Required Approver Role</Label>
                    <Input
                      id="node-role"
                      value={selectedNode.data.approvalRole ?? 'operator'}
                      onChange={(e) => updateSelectedNodeData({ approvalRole: e.target.value })}
                    />
                  </div>
                )}

                <div className="space-y-1">
                  <Label htmlFor="node-desc">Description</Label>
                  <Input
                    id="node-desc"
                    value={selectedNode.data.description ?? ''}
                    onChange={(e) => updateSelectedNodeData({ description: e.target.value })}
                  />
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Execution Timeline & Run History */}
      <Card>
        <CardHeader>
          <CardTitle>Workflow Run History & Execution Timeline</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {runs.map((run) => (
            <div key={run.id} className="rounded-md border border-border bg-secondary/20 p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="font-mono font-semibold">{run.id}</span>
                  <span className="font-medium">{run.workflowName}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-muted-foreground">{run.triggeredBy} · {formatRelativeTime(run.startedAt)} · {formatDuration(run.durationMs)}</span>
                  <Badge variant={run.status === 'completed' ? 'success' : run.status === 'awaiting_approval' ? 'warning' : 'destructive'}>
                    {run.status}
                  </Badge>
                  {(run.status === 'running' || run.status === 'awaiting_approval') && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-6 px-2 text-[10px]"
                      onClick={() => cancelRunMutation.mutate(run.id)}
                    >
                      Cancel
                    </Button>
                  )}
                </div>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">
                {run.steps.map((step) => (
                  <div key={step.nodeId} className="rounded border border-border bg-card p-2 text-[11px]">
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-medium truncate">{step.nodeLabel}</span>
                      <CheckCircle2 className={`h-3 w-3 shrink-0 ${step.status === 'completed' ? 'text-emerald-400' : 'text-amber-400'}`} />
                    </div>
                    <div className="mt-1 text-muted-foreground line-clamp-2">{step.outputSummary}</div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
