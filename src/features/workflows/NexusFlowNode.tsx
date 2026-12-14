import { Handle, Position, type NodeProps } from '@xyflow/react';
import {
  Bot,
  CheckSquare,
  Database,
  FileOutput,
  GitFork,
  Layers,
  MessageSquareCode,
  Shuffle,
  Webhook,
  Wrench,
} from 'lucide-react';
import { WorkflowNodeData, WorkflowNodeKind } from '@/types';
import { cn } from '@/lib/cn';

const KIND_META: Record<
  WorkflowNodeKind,
  { label: string; icon: typeof Wrench; badgeClass: string; barClass: string }
> = {
  trigger: {
    label: 'Trigger',
    icon: Webhook,
    badgeClass:
      'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300',
    barClass: 'bg-emerald-600 dark:bg-emerald-400',
  },
  mcp_tool: {
    label: 'MCP Tool',
    icon: Wrench,
    badgeClass:
      'border-primary/30 bg-primary/10 text-primary dark:border-primary/40 dark:bg-primary/15',
    barClass: 'bg-primary',
  },
  resource_reader: {
    label: 'Resource',
    icon: Database,
    badgeClass:
      'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-800/70 dark:bg-sky-950/60 dark:text-sky-300',
    barClass: 'bg-sky-600 dark:bg-sky-400',
  },
  prompt: {
    label: 'Prompt',
    icon: MessageSquareCode,
    badgeClass:
      'border-purple-200 bg-purple-50 text-purple-700 dark:border-purple-800/70 dark:bg-purple-950/60 dark:text-purple-300',
    barClass: 'bg-purple-600 dark:bg-purple-400',
  },
  condition: {
    label: 'Condition',
    icon: GitFork,
    badgeClass:
      'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/60 dark:text-amber-300',
    barClass: 'bg-amber-600 dark:bg-amber-400',
  },
  ai_agent: {
    label: 'AI Agent',
    icon: Bot,
    badgeClass:
      'border-indigo-200 bg-indigo-50 text-indigo-700 dark:border-indigo-800/70 dark:bg-indigo-950/60 dark:text-indigo-300',
    barClass: 'bg-indigo-600 dark:bg-indigo-400',
  },
  parallel: {
    label: 'Parallel',
    icon: Layers,
    badgeClass:
      'border-cyan-200 bg-cyan-50 text-cyan-800 dark:border-cyan-800/70 dark:bg-cyan-950/60 dark:text-cyan-300',
    barClass: 'bg-cyan-600 dark:bg-cyan-400',
  },
  approval: {
    label: 'Approval Gate',
    icon: CheckSquare,
    badgeClass:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300',
    barClass: 'bg-rose-600 dark:bg-rose-400',
  },
  transform: {
    label: 'Transform',
    icon: Shuffle,
    badgeClass:
      'border-teal-200 bg-teal-50 text-teal-800 dark:border-teal-800/70 dark:bg-teal-950/60 dark:text-teal-300',
    barClass: 'bg-teal-600 dark:bg-teal-400',
  },
  output: {
    label: 'Output',
    icon: FileOutput,
    badgeClass:
      'border-border bg-secondary text-secondary-foreground',
    barClass: 'bg-muted-foreground',
  },
};

export function NexusFlowNode({ data, selected }: NodeProps) {
  const nodeData = data as WorkflowNodeData;
  const meta = KIND_META[nodeData.kind] ?? KIND_META.mcp_tool;
  const Icon = meta.icon;

  const detailLine =
    nodeData.toolName ||
    nodeData.resourceUri ||
    nodeData.conditionExpr ||
    (nodeData.approvalRole ? `approver: ${nodeData.approvalRole}` : undefined) ||
    nodeData.agentModel;

  return (
    <div
      className={cn(
        'w-[216px] rounded-xl border bg-card px-3.5 py-2.5 text-xs shadow-sm transition-all',
        selected
          ? 'border-primary ring-2 ring-primary/25 shadow-md'
          : 'border-border hover:border-foreground/30',
      )}
    >
      {nodeData.kind !== 'trigger' && (
        <Handle
          type="target"
          position={Position.Left}
          className="!h-3 !w-3 !rounded-full !border-2 !border-card !bg-primary transition-transform hover:scale-125"
        />
      )}

      <div className="flex items-center justify-between gap-2">
        <span
          className={cn(
            'inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-semibold tracking-tight',
            meta.badgeClass,
          )}
        >
          <Icon className="h-3 w-3 shrink-0" />
          {meta.label}
        </span>
        <span className={cn('h-1.5 w-1.5 rounded-full shrink-0', meta.barClass)} />
      </div>

      <div className="mt-2 font-semibold text-[13px] leading-snug text-foreground truncate">
        {nodeData.label || meta.label}
      </div>

      {detailLine && (
        <div className="mt-1 rounded bg-secondary/70 px-1.5 py-0.5 font-mono text-[10px] text-primary truncate">
          {detailLine}
        </div>
      )}

      {nodeData.description && (
        <div className="mt-1 text-[11px] leading-snug text-muted-foreground line-clamp-2">
          {nodeData.description}
        </div>
      )}

      {nodeData.kind !== 'output' && (
        <Handle
          type="source"
          position={Position.Right}
          className="!h-3 !w-3 !rounded-full !border-2 !border-card !bg-primary transition-transform hover:scale-125"
        />
      )}
    </div>
  );
}
