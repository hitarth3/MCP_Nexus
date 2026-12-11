import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, Eye, Search } from 'lucide-react';
import { auditService } from '@/services';
import { AuditLogEntry } from '@/types';
import { useDebounce, useDocumentTitle } from '@/hooks';
import { formatTimestamp } from '@/lib/formatters';
import { exportToCsv } from '@/utils/csvExport';
import { ColumnDef, DataTable, ErrorState, JsonEditor, PageHeader } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';

export default function AuditLogsPage() {
  useDocumentTitle('Audit Logs');
  const [search, setSearch] = useState('');
  const [outcome, setOutcome] = useState('all');
  const [resourceType, setResourceType] = useState('all');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<AuditLogEntry | null>(null);

  const debouncedSearch = useDebounce(search, 220);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['audit-logs', debouncedSearch, outcome, resourceType, page],
    queryFn: () =>
      auditService.list({
        search: debouncedSearch,
        outcome,
        resourceType,
        page,
        pageSize: 15,
      }),
  });

  const handleExport = () => {
    if (!data?.items.length) return;
    exportToCsv(data.items, 'mcp-nexus-audit-logs.csv', [
      { key: 'timestamp', header: 'Timestamp' },
      { key: 'actor', header: 'Actor' },
      { key: 'actorRole', header: 'Role' },
      { key: 'action', header: 'Action' },
      { key: 'resourceType', header: 'Resource Type' },
      { key: 'resourceName', header: 'Resource' },
      { key: 'outcome', header: 'Outcome' },
      { key: 'correlationId', header: 'Correlation ID' },
    ]);
  };

  const columns: ColumnDef<AuditLogEntry>[] = [
    { key: 'timestamp', header: 'Timestamp', render: (a) => <span className="text-muted-foreground">{formatTimestamp(a.timestamp)}</span> },
    {
      key: 'actor',
      header: 'Actor',
      render: (a) => (
        <div>
          <div className="font-medium">{a.actor}</div>
          <div className="text-[11px] capitalize text-muted-foreground">{a.actorRole}</div>
        </div>
      ),
    },
    { key: 'action', header: 'Action', render: (a) => <span className="font-mono">{a.action}</span> },
    {
      key: 'resource',
      header: 'Resource',
      render: (a) => (
        <div className="flex items-center gap-1.5">
          <Badge variant="outline">{a.resourceType}</Badge>
          <span className="font-mono text-[11px]">{a.resourceName}</span>
        </div>
      ),
    },
    {
      key: 'outcome',
      header: 'Outcome',
      render: (a) => (
        <Badge variant={a.outcome === 'success' ? 'success' : a.outcome === 'denied' ? 'warning' : 'destructive'}>
          {a.outcome}
        </Badge>
      ),
    },
    { key: 'correlationId', header: 'Correlation ID', render: (a) => <span className="font-mono text-[11px] text-muted-foreground">{a.correlationId}</span> },
    {
      key: 'inspect',
      header: '',
      className: 'text-right',
      render: (a) => (
        <Button variant="ghost" size="sm" onClick={() => setSelected(a)}>
          <Eye className="h-3.5 w-3.5" />
          Details
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <PageHeader
        title="Audit Logs"
        subtitle="Immutable governance trail of server changes, tool invocations, approvals, and policy blocks."
        actions={
          <Button variant="outline" size="sm" onClick={handleExport} disabled={!data?.items.length}>
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </Button>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search actor, action, resource, or correlation ID..."
            className="pl-8"
          />
        </div>
        <Select value={outcome} onValueChange={setOutcome}>
          <SelectTrigger className="w-36" aria-label="Filter by outcome"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Outcomes</SelectItem>
            <SelectItem value="success">Success</SelectItem>
            <SelectItem value="denied">Denied</SelectItem>
            <SelectItem value="failure">Failure</SelectItem>
          </SelectContent>
        </Select>
        <Select value={resourceType} onValueChange={setResourceType}>
          <SelectTrigger className="w-40" aria-label="Filter by resource"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Resources</SelectItem>
            <SelectItem value="server">Server</SelectItem>
            <SelectItem value="tool">Tool</SelectItem>
            <SelectItem value="approval">Approval</SelectItem>
            <SelectItem value="policy">Policy</SelectItem>
            <SelectItem value="workflow">Workflow</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {isError ? (
        <ErrorState message={error instanceof Error ? error.message : 'Failed to load audit logs'} onRetry={() => refetch()} />
      ) : (
        <DataTable
          data={data?.items ?? []}
          columns={columns}
          getRowKey={(a) => a.id}
          isLoading={isLoading}
          page={data?.page}
          totalPages={data?.totalPages}
          onPageChange={setPage}
          onRowClick={(a) => setSelected(a)}
        />
      )}

      <Dialog open={Boolean(selected)} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-w-xl">
          {selected && (
            <>
              <DialogHeader>
                <DialogTitle className="font-mono">{selected.action}</DialogTitle>
                <DialogDescription>
                  {selected.actor} ({selected.actorRole}) · {selected.ipAddress} · {formatTimestamp(selected.timestamp)}
                </DialogDescription>
              </DialogHeader>
              <JsonEditor value={JSON.stringify(selected, null, 2)} readOnly height={240} ariaLabel="Audit log entry JSON" />
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
