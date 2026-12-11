import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Eye, RotateCw, Search } from 'lucide-react';
import { executionService, toolService } from '@/services';
import { ToolExecution } from '@/types';
import { useDebounce, useDocumentTitle } from '@/hooks';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { formatDuration, formatTimestamp } from '@/lib/formatters';
import {
  ColumnDef,
  ConfirmDialog,
  DataTable,
  ErrorState,
  ExecutionStatusBadge,
  JsonEditor,
  OperationBadge,
  PageHeader,
  RiskBadge,
} from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';

export default function ExecutionHistoryPage() {
  useDocumentTitle('Execution History');
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.session?.user);
  const addToast = useUiStore((s) => s.addToast);

  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<ToolExecution | null>(null);
  const [retryWriteTarget, setRetryWriteTarget] = useState<ToolExecution | null>(null);

  const debouncedSearch = useDebounce(search, 220);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['executions', debouncedSearch, status, page],
    queryFn: () => executionService.list({ search: debouncedSearch, status, page, pageSize: 10 }),
  });

  const retryMutation = useMutation({
    mutationFn: (exec: ToolExecution) =>
      toolService.execute({
        serverId: exec.serverId,
        toolId: exec.toolId,
        arguments: exec.sanitizedInput,
        source: 'playground',
        actorName: user?.name,
        actorRole: user?.role,
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['executions'] });
      addToast({
        title: res.approvalCreated ? `Approval staged (${res.approvalCreated.id})` : 'Execution retried',
        variant: res.approvalCreated ? 'warning' : 'success',
      });
    },
    onError: (err: Error) => addToast({ title: 'Retry failed', description: err.message, variant: 'error' }),
  });

  const handleRetryClick = (exec: ToolExecution) => {
    if (exec.operationType !== 'read') {
      setRetryWriteTarget(exec);
    } else {
      retryMutation.mutate(exec);
    }
  };

  const columns: ColumnDef<ToolExecution>[] = [
    {
      key: 'id',
      header: 'Execution ID',
      render: (e) => <span className="font-mono font-medium">{e.id}</span>,
    },
    { key: 'user', header: 'User', render: (e) => e.userName },
    { key: 'server', header: 'Server', render: (e) => e.serverName },
    {
      key: 'tool',
      header: 'Tool',
      render: (e) => (
        <div className="flex items-center gap-1.5">
          <span className="font-mono">{e.toolName}</span>
          <OperationBadge operation={e.operationType} />
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (e) => <ExecutionStatusBadge status={e.status} />,
    },
    {
      key: 'duration',
      header: 'Duration',
      render: (e) => <span className="font-mono text-muted-foreground">{formatDuration(e.durationMs)}</span>,
    },
    {
      key: 'correlationId',
      header: 'Correlation ID',
      render: (e) => <span className="font-mono text-[11px] text-muted-foreground">{e.correlationId}</span>,
    },
    {
      key: 'timestamp',
      header: 'Timestamp',
      render: (e) => <span className="text-muted-foreground">{formatTimestamp(e.timestamp)}</span>,
    },
    {
      key: 'actions',
      header: '',
      className: 'text-right',
      render: (e) => (
        <div className="flex items-center justify-end gap-1" onClick={(ev) => ev.stopPropagation()}>
          <Button variant="ghost" size="sm" onClick={() => setSelected(e)}>
            <Eye className="h-3.5 w-3.5" />
            Inspect
          </Button>
          <Button variant="outline" size="sm" onClick={() => handleRetryClick(e)}>
            <RotateCw className="h-3.5 w-3.5" />
            Retry
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <PageHeader
        title="Execution History"
        subtitle="Inspect sanitized MCP tool execution payloads, correlation traces, and safely retry operations."
      />

      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
        <div className="relative flex-1 max-w-sm">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search execution ID, tool, server, or correlation ID..."
            className="pl-8"
          />
        </div>
        <Select
          value={status}
          onValueChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
        >
          <SelectTrigger className="w-44" aria-label="Filter by status">
            <SelectValue placeholder="Status" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Statuses</SelectItem>
            <SelectItem value="success">Success</SelectItem>
            <SelectItem value="pending_approval">Pending Approval</SelectItem>
            <SelectItem value="error">Error</SelectItem>
            <SelectItem value="cancelled">Cancelled</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {isError ? (
        <ErrorState message={error instanceof Error ? error.message : 'Failed to load executions'} onRetry={() => refetch()} />
      ) : (
        <DataTable
          data={data?.items ?? []}
          columns={columns}
          getRowKey={(e) => e.id}
          isLoading={isLoading}
          page={data?.page}
          totalPages={data?.totalPages}
          onPageChange={setPage}
          onRowClick={(e) => setSelected(e)}
        />
      )}

      <Dialog open={Boolean(selected)} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
          {selected && (
            <>
              <DialogHeader>
                <DialogTitle className="font-mono">
                  {selected.id} · {selected.serverName}.{selected.toolName}
                </DialogTitle>
                <DialogDescription>
                  Correlation {selected.correlationId} · Request {selected.requestId} · {formatTimestamp(selected.timestamp)}
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap gap-2">
                  <ExecutionStatusBadge status={selected.status} />
                  <OperationBadge operation={selected.operationType} />
                  <RiskBadge risk={selected.riskLevel} />
                  <Badge variant="outline">Source: {selected.source}</Badge>
                </div>
                {selected.errorMessage && (
                  <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2.5 text-rose-700 dark:text-rose-300">
                    {selected.errorMessage}
                  </div>
                )}
                <div className="space-y-1">
                  <div className="font-semibold">Sanitized Input</div>
                  <JsonEditor value={JSON.stringify(selected.sanitizedInput, null, 2)} readOnly height={140} />
                </div>
                <div className="space-y-1">
                  <div className="font-semibold">Sanitized Output</div>
                  <JsonEditor
                    value={JSON.stringify(selected.sanitizedOutput ?? { note: 'No output payload' }, null, 2)}
                    readOnly
                    height={160}
                  />
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(retryWriteTarget)}
        onOpenChange={(open) => !open && setRetryWriteTarget(null)}
        title="Confirm Write/Destructive Retry"
        description={`"${retryWriteTarget?.toolName}" is a ${retryWriteTarget?.operationType} operation (${retryWriteTarget?.riskLevel} risk). Retrying will re-submit the request and may trigger a new approval gate.`}
        confirmLabel="Confirm Retry"
        destructive
        onConfirm={() => {
          if (retryWriteTarget) retryMutation.mutate(retryWriteTarget);
        }}
      />
    </div>
  );
}
