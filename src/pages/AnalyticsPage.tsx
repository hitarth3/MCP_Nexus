import { useQuery } from '@tanstack/react-query';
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
import { analyticsService } from '@/services';
import { useDocumentTitle } from '@/hooks';
import { formatCompactNumber, formatPercent } from '@/lib/formatters';
import { ErrorState, PageHeader, PageSkeleton } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

export default function AnalyticsPage() {
  useDocumentTitle('Analytics');
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['analytics'],
    queryFn: () => analyticsService.getOverview(),
  });

  if (isLoading) return <PageSkeleton />;
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : 'Failed to load analytics'} onRetry={() => refetch()} />;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Platform Analytics"
        subtitle="Request throughput, server latency percentiles, error trends, tool popularity, availability, and AI token usage."
        badge={<Badge variant="success">Live PostgreSQL Telemetry</Badge>}
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Request Throughput (req/min)</CardTitle>
            <CardDescription>Gateway MCP call volume and error rate per minute</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.throughputSeries}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="bucket" stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <RechartsTooltip contentStyle={{ backgroundColor: 'hsl(var(--card))', borderColor: 'hsl(var(--border))', fontSize: '12px' }} />
                <Area type="monotone" dataKey="requestsPerMin" stroke="#6366f1" fill="#6366f1" fillOpacity={0.2} />
              </AreaChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Execution Latency by Server (ms)</CardTitle>
            <CardDescription>p50 and p95 latency comparison</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.latencyByServer}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="serverName" stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <RechartsTooltip contentStyle={{ backgroundColor: 'hsl(var(--card))', borderColor: 'hsl(var(--border))', fontSize: '12px' }} />
                <Bar dataKey="p50" fill="#10b981" radius={[3, 3, 0, 0]} />
                <Bar dataKey="p95" fill="#6366f1" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Error Rate Trend (%)</CardTitle>
            <CardDescription>Daily failed or timed-out JSON-RPC percentage</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.errorRateTrend}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="bucket" stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <RechartsTooltip contentStyle={{ backgroundColor: 'hsl(var(--card))', borderColor: 'hsl(var(--border))', fontSize: '12px' }} />
                <Line type="monotone" dataKey="errorRate" stroke="#f43f5e" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>AI Assistant Token Usage</CardTitle>
            <CardDescription>Prompt and completion tokens consumed by orchestration runs</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.aiTokenUsage}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="bucket" stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <YAxis stroke="hsl(var(--muted-foreground))" fontSize={11} />
                <RechartsTooltip contentStyle={{ backgroundColor: 'hsl(var(--card))', borderColor: 'hsl(var(--border))', fontSize: '12px' }} />
                <Bar dataKey="promptTokens" fill="#6366f1" radius={[3, 3, 0, 0]} />
                <Bar dataKey="completionTokens" fill="#8b5cf6" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Top Tools by Popularity</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-border p-0">
            {data.toolPopularity.map((t) => (
              <div key={t.toolName} className="flex items-center justify-between px-4 py-2.5 text-xs">
                <div>
                  <div className="font-mono font-medium">{t.toolName}</div>
                  <div className="text-[11px] text-muted-foreground">{t.serverName}</div>
                </div>
                <div className="text-right font-mono">
                  <div>{formatCompactNumber(t.calls)} calls</div>
                  <div className="text-[11px] text-muted-foreground">{t.avgLatencyMs}ms avg</div>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Server Availability</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-border p-0">
            {data.serverAvailability.map((s) => (
              <div key={s.serverName} className="flex items-center justify-between px-4 py-2.5 text-xs">
                <span className="font-medium">{s.serverName}</span>
                <div className="flex items-center gap-3 font-mono">
                  <span className="text-muted-foreground">{s.incidents} incidents</span>
                  <Badge variant={s.uptimePercent >= 99.5 ? 'success' : s.uptimePercent >= 98 ? 'warning' : 'destructive'}>
                    {formatPercent(s.uptimePercent, 2)}
                  </Badge>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
