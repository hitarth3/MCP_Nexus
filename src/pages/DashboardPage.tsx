import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  GitBranch,
  RefreshCw,
  Server,
  ShieldAlert,
  WifiOff,
  Wrench,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { dashboardService } from '@/services';
import { TimeRange } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { formatCompactNumber, formatDuration, formatPercent, formatRelativeTime } from '@/lib/formatters';
import {
  ErrorState,
  ExecutionStatusBadge,
  PageHeader,
  PageSkeleton,
  RiskBadge,
  ServerStatusBadge,
} from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

export default function DashboardPage() {
  useDocumentTitle('Dashboard');
  const [range, setRange] = useState<TimeRange>('24h');

  const { data, isLoading, isFetching, isError, error, refetch } = useQuery({
    queryKey: ['dashboard', range],
    queryFn: () => dashboardService.getOverview(range),
  });

  if (isLoading) return <PageSkeleton />;
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : 'Unable to load dashboard'} onRetry={() => refetch()} />;
  }

  const { metrics, servers, recentExecutions, activeWorkflows, securityEvents } = data;

  const kpis = [
    { label: 'Registered Servers', value: metrics.totalServers, icon: Server, sub: `${metrics.degradedServers} degraded` },
    { label: 'Healthy Servers', value: metrics.healthyServers, icon: CheckCircle2, sub: 'Connected & passing probes', tone: 'text-emerald-400' },
    { label: 'Disconnected', value: metrics.disconnectedServers, icon: WifiOff, sub: 'Requires attention', tone: metrics.disconnectedServers > 0 ? 'text-rose-400' : 'text-muted-foreground' },
    { label: 'Discovered Tools', value: metrics.discoveredTools, icon: Wrench, sub: 'Across active manifests' },
    { label: 'Total Executions', value: formatCompactNumber(metrics.totalExecutions), icon: Activity, sub: `Range: ${range}` },
    { label: 'Success Rate', value: formatPercent(metrics.successRatePercent), icon: CheckCircle2, sub: 'Non-blocked executions', tone: 'text-emerald-400' },
    { label: 'Avg Latency', value: formatDuration(metrics.avgLatencyMs), icon: Clock, sub: 'Gateway round-trip' },
    { label: 'Pending Approvals', value: metrics.pendingApprovals, icon: AlertTriangle, sub: 'Awaiting operator sign-off', tone: metrics.pendingApprovals > 0 ? 'text-amber-400' : undefined },
    { label: 'Security Alerts', value: metrics.securityAlerts, icon: ShieldAlert, sub: 'Active governance flags', tone: 'text-rose-400' },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Infrastructure Overview"
        subtitle="Centralized MCP control plane telemetry, server health, and governance posture."
        badge={<Badge variant="outline">Live Control Plane</Badge>}
        actions={
          <>
            <Select value={range} onValueChange={(v) => setRange(v as TimeRange)}>
              <SelectTrigger className="w-28" aria-label="Time range">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="1h">Last 1h</SelectItem>
                <SelectItem value="6h">Last 6h</SelectItem>
                <SelectItem value="24h">Last 24h</SelectItem>
                <SelectItem value="7d">Last 7d</SelectItem>
                <SelectItem value="30d">Last 30d</SelectItem>
              </SelectContent>
            </Select>
            <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
              <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </>
        }
      />

      {/* KPI Grid */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <Card key={kpi.label} className="p-3.5">
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span>{kpi.label}</span>
                <Icon className={`h-3.5 w-3.5 ${kpi.tone ?? 'text-muted-foreground'}`} />
              </div>
              <div className="mt-1.5 text-xl font-semibold tracking-tight text-foreground">{kpi.value}</div>
              <div className="mt-0.5 text-[11px] text-muted-foreground">{kpi.sub}</div>
            </Card>
          );
        })}
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Tool Execution Trends</CardTitle>
            <CardDescription>Successful vs. failed and policy-blocked tool calls</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={metrics.executionTrends} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="bucket" stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <RechartsTooltip
                  contentStyle={{
                    backgroundColor: 'hsl(var(--card))',
                    borderColor: 'hsl(var(--border))',
                    fontSize: '12px',
                  }}
                />
                <Area type="monotone" dataKey="success" stroke="#176d5d" fill="#176d5d" fillOpacity={0.18} strokeWidth={2} />
                <Area type="monotone" dataKey="error" stroke="#b83227" fill="#b83227" fillOpacity={0.12} strokeWidth={1.5} />
              </AreaChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Request Latency (ms)</CardTitle>
            <CardDescription>p50, p95, and p99 gateway percentiles</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={metrics.latencySeries} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="bucket" stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <RechartsTooltip
                  contentStyle={{
                    backgroundColor: 'hsl(var(--card))',
                    borderColor: 'hsl(var(--border))',
                    fontSize: '12px',
                  }}
                />
                <Line type="monotone" dataKey="p50" stroke="#176d5d" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="p95" stroke="#b85627" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="p99" stroke="#c77d24" strokeWidth={1.5} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Tool usage + Server Health */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Tool Usage by Server</CardTitle>
            <CardDescription>Aggregated invocation volume per registered server</CardDescription>
          </CardHeader>
          <CardContent className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={metrics.toolUsageByServer} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="serverName" stroke="hsl(var(--muted-foreground))" fontSize={10} interval={0} angle={-12} textAnchor="end" height={45} />
                <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <RechartsTooltip
                  contentStyle={{
                    backgroundColor: 'hsl(var(--card))',
                    borderColor: 'hsl(var(--border))',
                    fontSize: '12px',
                  }}
                />
                <Bar dataKey="calls" fill="#b85627" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Server Health Overview</CardTitle>
              <CardDescription>Live probe status across configured MCP transports</CardDescription>
            </div>
            <Link to="/servers" className="text-xs text-primary font-medium hover:underline">
              Manage all
            </Link>
          </CardHeader>
          <CardContent className="divide-y divide-border p-0">
            {servers.map((srv) => (
              <Link
                key={srv.id}
                to={`/servers/${srv.id}`}
                className="flex items-center justify-between px-4 py-2.5 text-xs hover:bg-accent/50 transition-colors"
              >
                <div className="min-w-0">
                  <div className="font-medium text-foreground truncate">{srv.name}</div>
                  <div className="font-mono text-[11px] text-muted-foreground">
                    {srv.namespace} · {srv.transport} · {srv.toolCount} tools
                  </div>
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  <span className="font-mono text-[11px] text-muted-foreground">{formatDuration(srv.latencyMs)}</span>
                  <ServerStatusBadge status={srv.status} />
                </div>
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>

      {/* Bottom Row: Recent Executions, Active Workflows, Security Events */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-1">
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Recent Executions</CardTitle>
              <CardDescription>Latest MCP tool invocations</CardDescription>
            </div>
            <Link to="/executions" className="text-xs text-primary hover:underline">
              View all
            </Link>
          </CardHeader>
          <CardContent className="divide-y divide-border p-0">
            {recentExecutions.map((exec) => (
              <div key={exec.id} className="flex items-center justify-between px-4 py-2.5 text-xs">
                <div className="min-w-0">
                  <div className="font-mono font-medium text-foreground truncate">{exec.toolName}</div>
                  <div className="text-[11px] text-muted-foreground">
                    {exec.serverName} · {formatRelativeTime(exec.timestamp)}
                  </div>
                </div>
                <ExecutionStatusBadge status={exec.status} />
              </div>
            ))}
          </CardContent>
        </Card>

        <Card className="xl:col-span-1">
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Active Workflows</CardTitle>
              <CardDescription>Orchestration pipelines</CardDescription>
            </div>
            <Link to="/workflows" className="text-xs text-primary hover:underline">
              Open studio
            </Link>
          </CardHeader>
          <CardContent className="divide-y divide-border p-0">
            {activeWorkflows.map((wf) => (
              <Link key={wf.id} to="/workflows" className="flex items-center justify-between px-4 py-2.5 text-xs hover:bg-accent/50">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 font-medium text-foreground">
                    <GitBranch className="h-3.5 w-3.5 text-primary shrink-0" />
                    <span className="truncate">{wf.name}</span>
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    v{wf.version} · {wf.nodes.length} nodes · {formatRelativeTime(wf.updatedAt)}
                  </div>
                </div>
                <Badge variant={wf.status === 'published' ? 'success' : 'secondary'} className="capitalize">
                  {wf.status}
                </Badge>
              </Link>
            ))}
          </CardContent>
        </Card>

        <Card className="xl:col-span-1">
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Security Events</CardTitle>
              <CardDescription>Policy & injection alerts</CardDescription>
            </div>
            <Link to="/security" className="text-xs text-primary hover:underline">
              Security Center
            </Link>
          </CardHeader>
          <CardContent className="divide-y divide-border p-0">
            {securityEvents.map((ev) => (
              <div key={ev.id} className="px-4 py-2.5 text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-foreground truncate">{ev.title}</span>
                  <RiskBadge risk={ev.severity} />
                </div>
                <p className="text-[11px] text-muted-foreground line-clamp-2">{ev.description}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
