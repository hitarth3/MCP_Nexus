import { Handle, Position, type NodeProps } from '@xyflow/react';
import {
  Bot,
  CheckSquare,
  Database,
  FileOutput,
  GitFork,
  Layers,
  Shuffle,
  Webhook,
  Wrench,
} from 'lucide-react';
import { WorkflowNodeData, WorkflowNodeKind } from '@/types';
import { cn } from '@/lib/cn';

const KIND_META: Record<
  WorkflowNodeKind,
  { label: string; icon: typeof Wrench; accent: string }
> = {
  trigger: { label: 'Trigger', icon: Webhook, accent: 'border-emerald-500/40 text-emerald-400' },
  mcp_tool: { label: 'MCP Tool', icon: Wrench, accent: 'border-primary/40 text-primary' },
  resource_reader: { label: 'Resource', icon: Database, accent: 'border-sky-500/40 text-sky-400' },
  prompt: { label: 'Prompt', icon: Bot, accent: 'border-fuchsia-500/40 text-fuchsia-400' },
  condition: { label: 'Condition', icon: GitFork, accent: 'border-amber-500/40 text-amber-400' },
  ai_agent: { label: 'AI Agent', icon: Bot, accent: 'border-violet-500/40 text-violet-400' },
  parallel: { label: 'Parallel', icon: Layers, accent: 'border-cyan-500/40 text-cyan-400' },
  approval: { label: 'Approval', icon: CheckSquare, accent: 'border-rose-500/40 text-rose-400' },
  transform: { label: 'Transform', icon: Shuffle, accent: 'border-teal-500/40 text-teal-400' },
  output: { label: 'Output', icon: FileOutput, accent: 'border-zinc-500/40 text-muted-foreground' },
};

export function NexusFlowNode({ data, selected }: NodeProps) {
  const nodeData = data as WorkflowNodeData;
  const meta = KIND_META[nodeData.kind] ?? KIND_META.mcp_tool;
  const Icon = meta.icon;

  return (
    <div
      className={cn(
        'min-w-[185px] rounded-md border bg-card px-3 py-2 text-xs shadow-sm transition-colors',
        selected ? 'border-primary ring-1 ring-primary/40' : 'border-border',
      )}
    >
      {nodeData.kind !== 'trigger' && (
        <Handle type="target" position={Position.Left} className="!h-2.5 !w-2.5 !bg-primary !border-background" />
      )}
      <div className="flex items-center justify-between gap-2">
        <span className={cn('inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium', meta.accent)}>
          <Icon className="h-3 w-3" />
          {meta.label}
        </span>
      </div>
      <div className="mt-1.5 font-medium text-foreground truncate">{nodeData.label}</div>
      {nodeData.toolName && (
        <div className="mt-0.5 font-mono text-[10px] text-primary truncate">{nodeData.toolName}</div>
      )}
      {nodeData.description && (
        <div className="mt-0.5 text-[10px] text-muted-foreground truncate">{nodeData.description}</div>
      )}
      {nodeData.kind !== 'output' && (
        <Handle type="source" position={Position.Right} className="!h-2.5 !w-2.5 !bg-primary !border-background" />
      )}
    </div>
  );
}
