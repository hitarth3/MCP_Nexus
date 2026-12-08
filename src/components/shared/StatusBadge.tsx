import { Badge } from '@/components/ui/badge';
import { ApprovalStatus, ExecutionStatus, OperationType, RiskLevel, ServerStatus } from '@/types';

export function ServerStatusBadge({ status }: { status: ServerStatus }) {
  switch (status) {
    case 'healthy':
      return (
        <Badge variant="success">
          <span className="h-1.5 w-1.5 rounded-full bg-verdigris" />
          Healthy
        </Badge>
      );
    case 'degraded':
      return (
        <Badge variant="warning">
          <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
          Degraded
        </Badge>
      );
    case 'connecting':
      return (
        <Badge variant="default">
          <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse" />
          Connecting
        </Badge>
      );
    case 'disabled':
      return (
        <Badge variant="outline">
          <span className="h-1.5 w-1.5 rounded-full bg-zinc-500" />
          Disabled
        </Badge>
      );
    case 'disconnected':
    default:
      return (
        <Badge variant="destructive">
          <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
          Disconnected
        </Badge>
      );
  }
}

export function RiskBadge({ risk }: { risk: RiskLevel }) {
  const variant =
    risk === 'critical' || risk === 'high' ? 'destructive' : risk === 'medium' ? 'warning' : 'secondary';
  return <Badge variant={variant} className="capitalize">{risk}</Badge>;
}

export function OperationBadge({ operation }: { operation: OperationType }) {
  const variant = operation === 'destructive' ? 'destructive' : operation === 'write' ? 'warning' : 'outline';
  return <Badge variant={variant} className="capitalize">{operation}</Badge>;
}

export function ExecutionStatusBadge({ status }: { status: ExecutionStatus }) {
  switch (status) {
    case 'success':
      return <Badge variant="success">Success</Badge>;
    case 'pending_approval':
      return <Badge variant="warning">Pending Approval</Badge>;
    case 'cancelled':
      return <Badge variant="outline">Cancelled</Badge>;
    case 'timeout':
    case 'error':
    default:
      return <Badge variant="destructive">{status === 'timeout' ? 'Timeout' : 'Error'}</Badge>;
  }
}

export function ApprovalStatusBadge({ status }: { status: ApprovalStatus }) {
  switch (status) {
    case 'approved':
      return <Badge variant="success">Approved</Badge>;
    case 'pending':
      return <Badge variant="warning">Pending</Badge>;
    case 'rejected':
      return <Badge variant="destructive">Rejected</Badge>;
    case 'expired':
    default:
      return <Badge variant="outline">Expired</Badge>;
  }
}
