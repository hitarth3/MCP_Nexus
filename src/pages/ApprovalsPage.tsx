import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Clock, X } from 'lucide-react';
import { approvalService } from '@/services';
import { ApprovalRequest, ApprovalStatus } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { formatRelativeTime, formatTimestamp } from '@/lib/formatters';
import {
  ApprovalStatusBadge,
  EmptyState,
  ErrorState,
  JsonEditor,
  PageHeader,
  PermissionGuard,
  RiskBadge,
  TableSkeleton,
} from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';

export default function ApprovalsPage() {
  useDocumentTitle('Approvals');
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.session?.user);
  const addToast = useUiStore((s) => s.addToast);

  const [tab, setTab] = useState<ApprovalStatus | 'all'>('pending');
  const [reasons, setReasons] = useState<Record<string, string>>({});

  const { data: approvals, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['approvals', tab],
    queryFn: () => approvalService.list(tab),
  });

  const decideMutation = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: 'approve' | 'reject' }) =>
      approvalService.decide(id, decision, {
        decidedBy: user?.name ?? 'Operator',
        reason: reasons[id] || (decision === 'approve' ? 'Verified and approved' : 'Rejected by reviewer'),
      }),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['approvals'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      addToast({
        title: `Request ${updated.id} ${updated.status}`,
        variant: updated.status === 'approved' ? 'success' : 'warning',
      });
    },
    onError: (err: Error) => addToast({ title: 'Decision error', description: err.message, variant: 'error' }),
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title="Governance Approvals"
        subtitle="Review proposed write or destructive MCP tool executions, inspect affected resources, and record sign-off decisions."
      />

      <Tabs value={tab} onValueChange={(v) => setTab(v as ApprovalStatus | 'all')}>
        <TabsList>
          <TabsTrigger value="pending">Pending</TabsTrigger>
          <TabsTrigger value="approved">Approved</TabsTrigger>
          <TabsTrigger value="rejected">Rejected</TabsTrigger>
          <TabsTrigger value="expired">Expired</TabsTrigger>
          <TabsTrigger value="all">All</TabsTrigger>
        </TabsList>
      </Tabs>

      {isLoading ? (
        <TableSkeleton rows={4} cols={4} />
      ) : isError ? (
        <ErrorState message={error instanceof Error ? error.message : 'Failed to load approvals'} onRetry={() => refetch()} />
      ) : !approvals || approvals.length === 0 ? (
        <EmptyState title={`No ${tab === 'all' ? '' : tab} approval requests`} />
      ) : (
        <div className="space-y-3">
          {approvals.map((apr: ApprovalRequest) => (
            <Card key={apr.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <CardTitle className="font-mono">{apr.id}</CardTitle>
                    <ApprovalStatusBadge status={apr.status} />
                    <RiskBadge risk={apr.riskLevel} />
                    <Badge variant="outline">{apr.source}</Badge>
                  </div>
                  <CardDescription>
                    {apr.proposedAction}
                  </CardDescription>
                </div>
                <div className="text-right text-[11px] text-muted-foreground shrink-0">
                  <div>Requested by {apr.requestedBy} ({apr.requestedByRole})</div>
                  <div className="flex items-center justify-end gap-1 mt-0.5">
                    <Clock className="h-3 w-3" />
                    Expires {formatTimestamp(apr.expiresAt)}
                  </div>
                </div>
              </CardHeader>

              <CardContent className="space-y-3 text-xs">
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                  <div>
                    <div className="font-semibold mb-1">Affected Resources & Metadata</div>
                    <div className="space-y-1 text-muted-foreground">
                      <div>Server: <span className="text-foreground font-medium">{apr.serverName}</span> · Tool: <code className="font-mono text-primary">{apr.toolName}</code></div>
                      <div>Correlation ID: <code className="font-mono">{apr.correlationId}</code></div>
                      <div className="flex flex-wrap gap-1 pt-1">
                        {apr.affectedResources.map((r) => (
                          <Badge key={r} variant="secondary" className="font-mono text-[10px]">
                            {r}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  </div>
                  <div>
                    <div className="font-semibold mb-1">Proposed Arguments</div>
                    <JsonEditor value={JSON.stringify(apr.arguments, null, 2)} readOnly height={105} ariaLabel={`Arguments for ${apr.id}`} />
                  </div>
                </div>

                {apr.status === 'pending' ? (
                  <div className="flex flex-col gap-2 border-t border-border pt-3 sm:flex-row sm:items-center sm:justify-between">
                    <Input
                      value={reasons[apr.id] ?? ''}
                      onChange={(e) => setReasons((prev) => ({ ...prev, [apr.id]: e.target.value }))}
                      placeholder="Optional approval or rejection rationale..."
                      className="max-w-md"
                    />
                    <PermissionGuard action="approvals:decide">
                      <div className="flex items-center gap-2">
                        <Button
                          variant="destructive"
                          size="sm"
                          onClick={() => decideMutation.mutate({ id: apr.id, decision: 'reject' })}
                          disabled={decideMutation.isPending}
                        >
                          <X className="h-3.5 w-3.5" />
                          Reject
                        </Button>
                        <Button
                          size="sm"
                          onClick={() => decideMutation.mutate({ id: apr.id, decision: 'approve' })}
                          disabled={decideMutation.isPending}
                        >
                          <Check className="h-3.5 w-3.5" />
                          Approve
                        </Button>
                      </div>
                    </PermissionGuard>
                  </div>
                ) : (
                  apr.decidedBy && (
                    <div className="border-t border-border pt-2.5 text-[11px] text-muted-foreground">
                      Decision by <span className="font-medium text-foreground">{apr.decidedBy}</span> ({formatRelativeTime(apr.decidedAt)}): {apr.decisionReason}
                    </div>
                  )
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
