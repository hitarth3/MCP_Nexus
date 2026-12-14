import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  addEdge,
  Background,
  BackgroundVariant,
  Connection,
  ConnectionLineType,
  Controls,
  Edge,
  MarkerType,
  MiniMap,
  Node,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  CheckSquare,
  Clock,
  Database,
  Download,
  FileOutput,
  FilePlus2,
  GitFork,
  Layers,
  LayoutGrid,
  Maximize2,
  MessageSquareCode,
  Play,
  Plus,
  Save,
  ShieldCheck,
  Shuffle,
  Trash2,
  Upload,
  Webhook,
  Wrench,
  XCircle,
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

const NODE_LIBRARY: Array<{
  kind: WorkflowNodeKind;
  label: string;
  description: string;
  icon: typeof Wrench;
}> = [
  { kind: 'trigger', label: 'Trigger', description: 'Webhook, cron, or manual trigger', icon: Webhook },
  { kind: 'mcp_tool', label: 'MCP Tool', description: 'Invoke a discovered MCP tool', icon: Wrench },
  { kind: 'resource_reader', label: 'Resource Reader', description: 'Read MCP URI resource', icon: Database },
  { kind: 'prompt', label: 'Prompt', description: 'Render an MCP server prompt', icon: MessageSquareCode },
  { kind: 'condition', label: 'Condition', description: 'Branch on expression', icon: GitFork },
  { kind: 'ai_agent', label: 'AI Agent', description: 'Reasoning & synthesis step', icon: Bot },
  { kind: 'parallel', label: 'Parallel Fan-Out', description: 'Run downstream steps concurrently', icon: Layers },
  { kind: 'approval', label: 'Approval Gate', description: 'Require human sign-off', icon: CheckSquare },
  { kind: 'transform', label: 'Data Transform', description: 'Map or filter JSON payload', icon: Shuffle },
  { kind: 'output', label: 'Output', description: 'Return or emit final result', icon: FileOutput },
];

const nodeTypes = { nexusNode: NexusFlowNode };

const defaultEdgeOptions = {
  type: 'smoothstep' as const,
  markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
};

function layoutDagNodes(nodes: Node<WorkflowNodeData>[], edges: Edge[]): Node<WorkflowNodeData>[] {
  if (nodes.length === 0) return nodes;

  const inDegree = new Map<string, number>();
  const children = new Map<string, string[]>();
  for (const n of nodes) {
    inDegree.set(n.id, 0);
    children.set(n.id, []);
  }
  for (const e of edges) {
    if (inDegree.has(e.target) && children.has(e.source)) {
      inDegree.set(e.target, (inDegree.get(e.target) ?? 0) + 1);
      children.get(e.source)!.push(e.target);
    }
  }

  const level = new Map<string, number>();
  const queue: string[] = [];
  for (const [id, deg] of inDegree.entries()) {
    if (deg === 0) {
      level.set(id, 0);
      queue.push(id);
    }
  }

  while (queue.length > 0) {
    const curr = queue.shift()!;
    const currLvl = level.get(curr) ?? 0;
    for (const next of children.get(curr) ?? []) {
      level.set(next, Math.max(level.get(next) ?? 0, currLvl + 1));
      const rem = (inDegree.get(next) ?? 1) - 1;
      inDegree.set(next, rem);
      if (rem <= 0) queue.push(next);
    }
  }

  const columns = new Map<number, Node<WorkflowNodeData>[]>();
  for (const n of nodes) {
    const col = level.get(n.id) ?? 0;
    if (!columns.has(col)) columns.set(col, []);
    columns.get(col)!.push(n);
  }

  const posById = new Map<string, { x: number; y: number }>();
  for (const [col, colNodes] of columns.entries()) {
    const startY = Math.max(40, 180 - ((colNodes.length - 1) * 140) / 2);
    colNodes.forEach((n, idx) => {
      posById.set(n.id, { x: 40 + col * 265, y: startY + idx * 140 });
    });
  }

  return nodes.map((n) => ({
    ...n,
    position: posById.get(n.id) ?? n.position,
  }));
}

function WorkflowBuilderStudio() {
  useDocumentTitle('Workflow Builder');
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);
  const theme = useUiStore((s) => s.theme);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { screenToFlowPosition, fitView } = useReactFlow();

  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string>('');
  const [workflowName, setWorkflowName] = useState('Untitled Workflow');
  const [workflowDescription, setWorkflowDescription] = useState('Visual MCP orchestration workflow');
  const [templateKey, setTemplateKey] = useState<string>('');
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<WorkflowNodeData>>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [hasInitialized, setHasInitialized] = useState(false);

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

  const { data: examples } = useQuery({
    queryKey: ['workflow-examples'],
    queryFn: () => workflowService.getExamples(),
  });

  const workflows = useMemo(() => wfData?.workflows ?? [], [wfData]);
  const runs = wfData?.runs ?? [];
  const servers = serversData?.items ?? [];

  const scheduleFitView = useCallback(() => {
    requestAnimationFrame(() => {
      fitView({ padding: 0.18, duration: 220 });
    });
  }, [fitView]);

  const loadWorkflow = useCallback(
    (wf: WorkflowDefinition) => {
      setSelectedWorkflowId(wf.id);
      setWorkflowName(wf.name);
      setWorkflowDescription(wf.description || 'Visual MCP orchestration workflow');
      setNodes((wf.nodes ?? []) as Node<WorkflowNodeData>[]);
      setEdges((wf.edges ?? []) as Edge[]);
      setSelectedNodeId(null);
      scheduleFitView();
    },
    [setNodes, setEdges, scheduleFitView],
  );

  useEffect(() => {
    if (!hasInitialized && workflows.length > 0) {
      setHasInitialized(true);
      loadWorkflow(workflows[0]);
    }
  }, [hasInitialized, workflows, loadWorkflow]);

  const startNewWorkflow = () => {
    setHasInitialized(true);
    setSelectedWorkflowId('');
    setWorkflowName('New MCP Workflow');
    setWorkflowDescription('Multi-step MCP orchestration pipeline');
    const triggerId = `trigger-${Date.now()}`;
    const outputId = `output-${Date.now() + 1}`;
    setNodes([
      {
        id: triggerId,
        type: 'nexusNode',
        position: { x: 80, y: 160 },
        data: { label: 'Manual Trigger', kind: 'trigger', description: 'Starts workflow execution' },
      },
      {
        id: outputId,
        type: 'nexusNode',
        position: { x: 390, y: 160 },
        data: { label: 'Workflow Output', kind: 'output', description: 'Emits final result' },
      },
    ]);
    setEdges([{ id: `e-${Date.now()}`, source: triggerId, target: outputId }]);
    setSelectedNodeId(null);
    scheduleFitView();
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
        addToast({
          title: 'Invalid connection',
          description: 'Self-loops and duplicate edges are blocked.',
          variant: 'warning',
        });
        return;
      }
      setEdges((eds) => addEdge({ ...params, id: `e-${Date.now()}` }, eds));
    },
    [isValidConnection, setEdges, addToast],
  );

  const addNode = useCallback(
    (kind: WorkflowNodeKind, pos?: { x: number; y: number }) => {
      const meta = NODE_LIBRARY.find((n) => n.kind === kind) ?? NODE_LIBRARY[1];
      const id = `n-${Date.now()}`;
      setNodes((nds) => {
        const fallbackPos = {
          x: 120 + (nds.length % 4) * 230,
          y: 90 + Math.floor(nds.length / 4) * 145,
        };
        const newNode: Node<WorkflowNodeData> = {
          id,
          type: 'nexusNode',
          position: pos ?? fallbackPos,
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
      const position = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      addNode(kind, { x: position.x - 108, y: position.y - 34 });
    },
    [addNode, screenToFlowPosition],
  );

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId],
  );

  const updateSelectedNodeData = (patch: Partial<WorkflowNodeData>) => {
    if (!selectedNodeId) return;
    setNodes((nds) =>
      nds.map((n) => (n.id === selectedNodeId ? { ...n, data: { ...n.data, ...patch } } : n)),
    );
  };

  const deleteSelectedNode = () => {
    if (!selectedNodeId) return;
    const targetId = selectedNodeId;
    setNodes((nds) => nds.filter((n) => n.id !== targetId));
    setEdges((eds) => eds.filter((e) => e.source !== targetId && e.target !== targetId));
    setSelectedNodeId(null);
  };

  const handleAutoLayout = () => {
    setNodes((nds) => layoutDagNodes(nds, edges));
    scheduleFitView();
  };

  const validateWorkflow = async (): Promise<string[]> => {
    const localIssues: string[] = [];
    if (!nodes.some((n) => n.data.kind === 'trigger')) localIssues.push('Missing a Trigger node');
    if (!nodes.some((n) => n.data.kind === 'output')) localIssues.push('Missing an Output node');
    if (localIssues.length > 0) return localIssues;
    try {
      const serverCheck = await workflowService.validate(
        nodes.map((n) => ({ id: n.id, type: 'nexusNode', position: n.position, data: n.data })),
        edges.map((e) => ({
          id: e.id,
          source: e.source,
          target: e.target,
          label: typeof e.label === 'string' ? e.label : undefined,
        })),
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
        name: workflowName.trim() || 'Untitled Workflow',
        description: workflowDescription.trim() || 'Visual MCP orchestration workflow',
        status: existing?.status ?? 'draft',
        version: existing?.version ?? '0.1.0',
        updatedAt: new Date().toISOString(),
        updatedBy: 'Operator',
        nodes: nodes.map((n) => ({ id: n.id, type: 'nexusNode', position: n.position, data: n.data })),
        edges: edges.map((e) => ({
          id: e.id,
          source: e.source,
          target: e.target,
          label: typeof e.label === 'string' ? e.label : undefined,
        })),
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
        variant:
          run.status === 'awaiting_approval' ? 'warning' : run.status === 'failed' ? 'error' : 'success',
      });
    },
    onError: (err: Error) =>
      addToast({ title: 'Workflow execution error', description: err.message, variant: 'error' }),
  });

  const cancelRunMutation = useMutation({
    mutationFn: (runId: string) => workflowService.cancelRun(runId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workflows'] });
      addToast({ title: 'Workflow run cancelled', variant: 'default' });
    },
  });

  const handleExportJson = () => {
    const data = JSON.stringify(
      { name: workflowName, description: workflowDescription, nodes, edges },
      null,
      2,
    );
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
          setHasInitialized(true);
          setSelectedWorkflowId('');
          setNodes(parsed.nodes);
          setEdges(parsed.edges);
          if (parsed.name) setWorkflowName(parsed.name);
          if (parsed.description) setWorkflowDescription(parsed.description);
          setSelectedNodeId(null);
          scheduleFitView();
          addToast({ title: 'Workflow JSON imported', variant: 'success' });
        } else {
          addToast({ title: 'Workflow JSON must contain nodes and edges arrays', variant: 'error' });
        }
      } catch {
        addToast({ title: 'Invalid workflow JSON file', variant: 'error' });
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  const serverTools = (tools ?? []).filter(
    (t) => !selectedNode?.data.serverId || t.serverId === selectedNode.data.serverId,
  );

  const hasTrigger = nodes.some((n) => n.data.kind === 'trigger');
  const hasOutput = nodes.some((n) => n.data.kind === 'output');

  return (
    <div className="space-y-4">
      <PageHeader
        title="Workflow Builder"
        subtitle="Design multi-step MCP orchestration pipelines with approval gates and dynamic tool bindings."
        badge={
          <Badge variant={hasTrigger && hasOutput ? 'success' : 'warning'} className="font-mono text-[10px]">
            {nodes.length} nodes · {edges.length} edges
          </Badge>
        }
        actions={
          <>
            <Button variant="outline" size="sm" onClick={startNewWorkflow}>
              <FilePlus2 className="h-3.5 w-3.5" />
              New Workflow
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => saveMutation.mutate()}
              disabled={saveMutation.isPending}
            >
              <Save className="h-3.5 w-3.5" />
              {saveMutation.isPending ? 'Saving...' : 'Save Draft'}
            </Button>
            <Button size="sm" onClick={() => runMutation.mutate()} disabled={runMutation.isPending}>
              <Play className="h-3.5 w-3.5" />
              {runMutation.isPending ? 'Running...' : 'Run Workflow'}
            </Button>
          </>
        }
      />

      {/* Studio Control Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-card px-3 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <Select
            value={selectedWorkflowId}
            onValueChange={(id) => {
              const found = workflows.find((w) => w.id === id);
              if (found) loadWorkflow(found);
            }}
          >
            <SelectTrigger className="h-8 w-56 text-xs" aria-label="Select workflow">
              <SelectValue placeholder={workflows.length > 0 ? 'Choose workflow...' : 'Unsaved draft'} />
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
            value={templateKey}
            onValueChange={(idx) => {
              const tpl = (examples ?? [])[Number(idx)];
              if (tpl) {
                setHasInitialized(true);
                setSelectedWorkflowId('');
                setWorkflowName(tpl.name);
                setWorkflowDescription(tpl.description || 'Template workflow');
                setNodes(tpl.nodes as Node<WorkflowNodeData>[]);
                setEdges(tpl.edges);
                setSelectedNodeId(null);
                setTemplateKey('');
                scheduleFitView();
                addToast({ title: `Loaded template: ${tpl.name}`, variant: 'default' });
              }
            }}
          >
            <SelectTrigger className="h-8 w-48 text-xs" aria-label="Load template">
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
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button variant="ghost" size="sm" className="h-8 text-xs" onClick={handleAutoLayout}>
            <LayoutGrid className="h-3.5 w-3.5" />
            Auto Layout
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="h-8 text-xs"
            onClick={() => fitView({ padding: 0.18, duration: 220 })}
          >
            <Maximize2 className="h-3.5 w-3.5" />
            Fit View
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="h-8 text-xs"
            onClick={async () => {
              const issues = await validateWorkflow();
              addToast({
                title: issues.length === 0 ? 'Workflow DAG valid' : 'Validation errors',
                description:
                  issues.length === 0 ? 'No cycles or invalid references detected.' : issues.join(' · '),
                variant: issues.length === 0 ? 'success' : 'warning',
              });
            }}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Validate
          </Button>
          <Button variant="outline" size="sm" className="h-8 text-xs" onClick={handleExportJson}>
            <Download className="h-3.5 w-3.5" />
            Export
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="h-8 text-xs"
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload className="h-3.5 w-3.5" />
            Import
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".json"
            className="hidden"
            onChange={handleImportJson}
          />
        </div>
      </div>

      {/* 3-Pane Studio Workspace */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[248px_minmax(0,1fr)_316px]">
        {/* Node Library */}
        <Card className="flex flex-col xl:h-[580px]">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Node Library</CardTitle>
            <p className="text-[11px] text-muted-foreground">Drag onto canvas or click to insert</p>
          </CardHeader>
          <CardContent className="flex-1 overflow-y-auto space-y-1.5 pr-3">
            {NODE_LIBRARY.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  type="button"
                  key={item.kind}
                  draggable
                  onDragStart={(e) => e.dataTransfer.setData('application/nexus-node-kind', item.kind)}
                  onClick={() => addNode(item.kind)}
                  className="flex w-full cursor-grab items-center justify-between gap-2 rounded-lg border border-border bg-secondary/40 px-2.5 py-2 text-left text-xs transition-colors hover:border-primary/40 hover:bg-accent active:cursor-grabbing"
                >
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-border bg-card text-primary">
                      <Icon className="h-3.5 w-3.5" />
                    </span>
                    <div className="min-w-0">
                      <div className="font-medium text-foreground leading-tight">{item.label}</div>
                      <div className="mt-0.5 text-[10px] text-muted-foreground leading-snug line-clamp-1">
                        {item.description}
                      </div>
                    </div>
                  </div>
                  <Plus className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                </button>
              );
            })}
          </CardContent>
        </Card>

        {/* React Flow Canvas */}
        <div
          className="relative h-[460px] xl:h-[580px] rounded-xl border border-border bg-card overflow-hidden"
          onDragOver={(e) => e.preventDefault()}
          onDrop={onDrop}
        >
          <div className="pointer-events-none absolute left-3 top-3 z-10 flex items-center gap-2 rounded-lg border border-border bg-card/95 px-2.5 py-1.5 text-[11px] shadow-sm backdrop-blur-sm">
            <span className="font-semibold text-foreground truncate max-w-[200px]">
              {workflowName || 'Untitled Workflow'}
            </span>
            <span className="text-muted-foreground">·</span>
            <span className="text-muted-foreground">Connect handles or press Backspace to delete</span>
          </div>

          {nodes.length === 0 && (
            <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 p-6 text-center pointer-events-none">
              <div className="rounded-xl border border-dashed border-border bg-card/95 p-6 shadow-sm pointer-events-auto max-w-sm">
                <p className="text-sm font-semibold text-foreground">Empty Workflow Canvas</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Pick a node from the library, load a template above, or start with a Trigger → Output skeleton.
                </p>
                <Button size="sm" className="mt-3" onClick={startNewWorkflow}>
                  <FilePlus2 className="h-3.5 w-3.5" />
                  Create Starter Flow
                </Button>
              </div>
            </div>
          )}

          <ReactFlow
            nodes={nodes}
            edges={edges}
            colorMode={theme}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_, node) => setSelectedNodeId(node.id)}
            onPaneClick={() => setSelectedNodeId(null)}
            onNodesDelete={(deleted) => {
              if (deleted.some((n) => n.id === selectedNodeId)) {
                setSelectedNodeId(null);
              }
            }}
            nodeTypes={nodeTypes}
            defaultEdgeOptions={defaultEdgeOptions}
            connectionLineType={ConnectionLineType.SmoothStep}
            fitView
            fitViewOptions={{ padding: 0.2 }}
          >
            <Background
              variant={BackgroundVariant.Dots}
              gap={18}
              size={1.2}
              color="hsl(var(--border))"
            />
            <Controls position="bottom-left" showInteractive={false} />
            <MiniMap
              position="bottom-right"
              pannable
              zoomable
              nodeStrokeWidth={2}
              className="!h-24 !w-36"
            />
          </ReactFlow>
        </div>

        {/* Node & Workflow Inspector */}
        <Card className="flex flex-col xl:h-[580px]">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Inspector</CardTitle>
            <p className="text-[11px] text-muted-foreground">
              {selectedNode ? 'Configure selected DAG node' : 'Workflow metadata & node settings'}
            </p>
          </CardHeader>
          <CardContent className="flex-1 overflow-y-auto space-y-3 text-xs pr-3">
            <div className="space-y-1">
              <Label htmlFor="wf-title">Workflow Name</Label>
              <Input
                id="wf-title"
                value={workflowName}
                onChange={(e) => setWorkflowName(e.target.value)}
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="wf-desc">Workflow Description</Label>
              <Input
                id="wf-desc"
                value={workflowDescription}
                onChange={(e) => setWorkflowDescription(e.target.value)}
              />
            </div>

            {!selectedNode ? (
              <div className="rounded-lg border border-dashed border-border bg-secondary/20 p-4 text-center text-muted-foreground">
                Click any node on the canvas to edit its label, server tool binding, arguments, or conditions.
              </div>
            ) : (
              <div className="space-y-3 border-t border-border pt-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <Badge variant="outline" className="font-mono text-[10px]">
                      {selectedNode.data.kind}
                    </Badge>
                    <span className="font-mono text-[10px] text-muted-foreground truncate">
                      {selectedNode.id}
                    </span>
                  </div>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-destructive hover:bg-destructive/10 hover:text-destructive"
                    onClick={deleteSelectedNode}
                    title="Delete selected node"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Remove
                  </Button>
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
                        onValueChange={(serverId) =>
                          updateSelectedNodeData({ serverId, toolId: '', toolName: '' })
                        }
                      >
                        <SelectTrigger aria-label="Node MCP Server">
                          <SelectValue placeholder="All / select server" />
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
                          <SelectValue placeholder={selectedNode.data.toolName || 'Select tool'} />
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
                    <div className="space-y-1">
                      <Label htmlFor="node-config-json">Tool Arguments (JSON)</Label>
                      <Textarea
                        id="node-config-json"
                        rows={3}
                        className="font-mono text-[11px]"
                        placeholder='{"limit": 20}'
                        value={selectedNode.data.configJson ?? ''}
                        onChange={(e) => updateSelectedNodeData({ configJson: e.target.value })}
                      />
                    </div>
                  </>
                )}

                {selectedNode.data.kind === 'resource_reader' && (
                  <div className="space-y-1">
                    <Label htmlFor="node-resource-uri">Resource URI</Label>
                    <Input
                      id="node-resource-uri"
                      className="font-mono text-[11px]"
                      placeholder="postgres://tables/mcp_events"
                      value={selectedNode.data.resourceUri ?? ''}
                      onChange={(e) => updateSelectedNodeData({ resourceUri: e.target.value })}
                    />
                  </div>
                )}

                {selectedNode.data.kind === 'prompt' && (
                  <div className="space-y-1">
                    <Label htmlFor="node-prompt-json">Prompt Arguments (JSON)</Label>
                    <Textarea
                      id="node-prompt-json"
                      rows={3}
                      className="font-mono text-[11px]"
                      placeholder='{"topic": "incident-summary"}'
                      value={selectedNode.data.configJson ?? ''}
                      onChange={(e) => updateSelectedNodeData({ configJson: e.target.value })}
                    />
                  </div>
                )}

                {selectedNode.data.kind === 'condition' && (
                  <div className="space-y-1">
                    <Label htmlFor="node-cond">Condition Expression</Label>
                    <Input
                      id="node-cond"
                      className="font-mono text-[11px]"
                      placeholder="steps['check'].output.count > 0"
                      value={selectedNode.data.conditionExpr ?? ''}
                      onChange={(e) => updateSelectedNodeData({ conditionExpr: e.target.value })}
                    />
                  </div>
                )}

                {selectedNode.data.kind === 'ai_agent' && (
                  <>
                    <div className="space-y-1">
                      <Label htmlFor="node-model">Model Identifier</Label>
                      <Input
                        id="node-model"
                        className="font-mono text-[11px]"
                        placeholder="gpt-4o-mini"
                        value={selectedNode.data.agentModel ?? ''}
                        onChange={(e) => updateSelectedNodeData({ agentModel: e.target.value })}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="node-prompt">Agent Instruction</Label>
                      <Textarea
                        id="node-prompt"
                        rows={3}
                        value={selectedNode.data.agentPrompt ?? ''}
                        onChange={(e) => updateSelectedNodeData({ agentPrompt: e.target.value })}
                      />
                    </div>
                  </>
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

                {selectedNode.data.kind === 'transform' && (
                  <div className="space-y-1">
                    <Label htmlFor="node-transform">Transform Mapping / Template</Label>
                    <Textarea
                      id="node-transform"
                      rows={3}
                      className="font-mono text-[11px]"
                      placeholder='{"summary": "{{steps.prev.output}}"}'
                      value={selectedNode.data.transformScript ?? ''}
                      onChange={(e) => updateSelectedNodeData({ transformScript: e.target.value })}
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
        <CardHeader className="pb-3">
          <CardTitle>Workflow Run History & Execution Timeline</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {runs.length === 0 ? (
            <div className="flex items-center justify-center gap-2 rounded-lg border border-dashed border-border bg-secondary/20 py-6 text-xs text-muted-foreground">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>No workflow runs recorded yet. Click Run Workflow above to evaluate this DAG.</span>
            </div>
          ) : (
            runs.map((run) => (
              <div key={run.id} className="rounded-lg border border-border bg-secondary/20 p-3 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-semibold">{run.id}</span>
                    <span className="font-medium">{run.workflowName}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-muted-foreground">
                      {run.triggeredBy} · {formatRelativeTime(run.startedAt)} · {formatDuration(run.durationMs)}
                    </span>
                    <Badge
                      variant={
                        run.status === 'completed'
                          ? 'success'
                          : run.status === 'awaiting_approval'
                            ? 'warning'
                            : 'destructive'
                      }
                    >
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
                  {run.steps.map((step) => {
                    const StepIcon =
                      step.status === 'completed'
                        ? CheckCircle2
                        : step.status === 'failed'
                          ? XCircle
                          : Clock;
                    const iconColor =
                      step.status === 'completed'
                        ? 'text-emerald-600 dark:text-emerald-400'
                        : step.status === 'failed'
                          ? 'text-rose-600 dark:text-rose-400'
                          : 'text-amber-600 dark:text-amber-400';

                    return (
                      <div key={step.nodeId} className="rounded-md border border-border bg-card p-2 text-[11px]">
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-medium truncate">{step.nodeLabel}</span>
                          <StepIcon className={`h-3.5 w-3.5 shrink-0 ${iconColor}`} />
                        </div>
                        <div className="mt-1 text-muted-foreground line-clamp-2">{step.outputSummary}</div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function WorkflowBuilderPage() {
  return (
    <ReactFlowProvider>
      <WorkflowBuilderStudio />
    </ReactFlowProvider>
  );
}
