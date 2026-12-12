import { describe, expect, it, beforeEach, afterEach, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TooltipProvider } from '@/components/ui/tooltip';
import { apiClient } from '@/services/apiClient';
import DashboardPage from '@/pages/DashboardPage';
import ServersPage from '@/pages/ServersPage';
import ToolExplorerPage from '@/pages/ToolExplorerPage';
import PlaygroundPage from '@/pages/PlaygroundPage';
import WorkflowBuilderPage from '@/pages/WorkflowBuilderPage';
import ApprovalsPage from '@/pages/ApprovalsPage';
import ProtocolInspectorPage from '@/pages/ProtocolInspectorPage';
import AnalyticsPage from '@/pages/AnalyticsPage';
import AuditLogsPage from '@/pages/AuditLogsPage';

const TEST_SERVERS = [
  {
    id: '11111111-1111-1111-1111-111111111111',
    name: 'PostgreSQL Production',
    namespace: 'pg-prod',
    description: 'Live PostgreSQL MCP server',
    transport: 'stdio',
    status: 'healthy',
    protocolVersion: '2025-03-26',
    toolsCount: 3,
    toolCount: 3,
    resourcesCount: 1,
    promptsCount: 1,
    latencyMs: 18,
    lastHealthCheck: '2026-12-01T10:00:00Z',
    disabled: false,
    trustLevel: 'verified',
    capabilities: { tools: true, resources: true, resourceSubscriptions: false, prompts: true, logging: true },
    config: { command: 'python', args: ['-m', 'mcp_servers.postgres_server'] },
    tags: ['database'],
  },
  {
    id: '22222222-2222-2222-2222-222222222222',
    name: 'GitHub Enterprise',
    namespace: 'gh-prod',
    description: 'Live GitHub MCP server',
    transport: 'streamable_http',
    status: 'healthy',
    protocolVersion: '2025-03-26',
    toolsCount: 4,
    toolCount: 4,
    resourcesCount: 1,
    promptsCount: 1,
    latencyMs: 42,
    lastHealthCheck: '2026-12-01T10:00:00Z',
    disabled: false,
    trustLevel: 'verified',
    capabilities: { tools: true, resources: true, resourceSubscriptions: false, prompts: true, logging: false },
    config: { url: 'https://mcp.internal/github', authType: 'bearer' },
    tags: ['vcs'],
  },
];

const TEST_TOOLS = [
  {
    id: '33333333-3333-3333-3333-333333333333',
    serverId: TEST_SERVERS[0].id,
    serverName: TEST_SERVERS[0].name,
    serverNamespace: TEST_SERVERS[0].namespace,
    name: 'query_readonly',
    namespacedId: 'pg-prod/query_readonly',
    description: 'Run parameterized SELECT query',
    operationType: 'read',
    riskLevel: 'low',
    requiresApproval: false,
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true },
    requiredPermissions: ['tools:execute'],
    inputSchema: { type: 'object', properties: { sql: { type: 'string' } }, required: ['sql'] },
    usageCount24h: 120,
    avgLatencyMs: 14,
  },
];

function renderWithProviders(ui: React.ReactElement, initialRoute = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe('MCP Nexus Pages (API Contract Integration)', () => {
  beforeEach(() => {
    vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/dashboard') {
        return {
          data: {
            metrics: {
              totalServers: 2,
              healthyServers: 2,
              degradedServers: 0,
              disconnectedServers: 0,
              discoveredTools: 7,
              totalExecutions: 124,
              successRatePercent: 98.4,
              avgLatencyMs: 24,
              pendingApprovals: 1,
              securityAlerts: 0,
              executionTrends: [{ bucket: '10:00', success: 14, error: 0 }],
              latencySeries: [{ bucket: '10:00', p50: 18, p95: 36, p99: 48 }],
              toolUsageByServer: [{ serverName: 'pg-prod', calls: 80 }],
            },
            servers: TEST_SERVERS,
            recentExecutions: [],
            activeWorkflows: [],
            securityEvents: [],
          },
        } as never;
      }
      if (url === '/servers') {
        return { data: { items: TEST_SERVERS, total: 2, page: 1, pageSize: 20 } } as never;
      }
      if (url === '/tools') {
        return { data: TEST_TOOLS } as never;
      }
      if (url === '/tools/semantic-search') {
        return { data: { hits: [], retrievalMode: 'hybrid', indexedToolCount: 1, candidateCount: 0, qdrantActive: true } } as never;
      }
      if (url === '/workflows') {
        return { data: { workflows: [], runs: [] } } as never;
      }
      if (url === '/workflows/examples') {
        return { data: [] } as never;
      }
      if (url === '/approvals') {
        return {
          data: [
            {
              id: 'apr-701',
              executionId: 'exe-701',
              requestedBy: 'developer@mcpnexus.local',
              requestedAt: '2026-12-01T10:00:00Z',
              expiresAt: '2026-12-01T11:00:00Z',
              status: 'pending',
              serverId: TEST_SERVERS[1].id,
              serverName: TEST_SERVERS[1].name,
              toolName: 'create_issue',
              operationType: 'write',
              riskLevel: 'medium',
              affectedResources: ['github://org/repo/issues'],
              arguments: { repository: 'org/repo', title: 'Investigate latency' },
              justification: 'Track incident from dashboard',
            },
          ],
        } as never;
      }
      if (url === '/inspector/messages') {
        return {
          data: [
            {
              id: 'msg-1',
              requestId: 'req-init-001',
              direction: 'request',
              serverId: TEST_SERVERS[0].id,
              serverName: TEST_SERVERS[0].name,
              transport: 'stdio',
              protocolVersion: '2025-03-26',
              method: 'initialize',
              durationMs: 12,
              timestamp: '2026-12-01T10:00:00Z',
              correlationId: 'corr-1',
              payload: { jsonrpc: '2.0', id: 'req-init-001', method: 'initialize' },
              isWriteOperation: false,
            },
          ],
        } as never;
      }
      if (url === '/executions') {
        return { data: { items: [], total: 0, page: 1, pageSize: 20 } } as never;
      }
      if (url === '/analytics') {
        return {
          data: {
            throughputSeries: [{ bucket: '10:00', requestsPerMin: 20, errors: 0 }],
            latencyByServer: [{ serverName: 'pg-prod', p50: 18, p95: 32 }],
            errorRateTrend: [{ bucket: '10:00', errorRate: 0.4 }],
            toolPopularity: [{ tool: 'pg-prod/query_readonly', calls: 120 }],
            serverAvailability: [{ serverName: 'pg-prod', uptimePercent: 99.9 }],
            tokenUsageSeries: [{ day: '2026-12-01', tokens: 4200, costUsd: 0.08 }],
          },
        } as never;
      }
      if (url === '/audit-logs') {
        return { data: { items: [], total: 0, page: 1, pageSize: 20 } } as never;
      }
      return { data: {} } as never;
    });

    vi.spyOn(apiClient, 'post').mockResolvedValue({ data: {} } as never);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders Dashboard overview metrics and charts', async () => {
    renderWithProviders(<DashboardPage />, '/');
    await waitFor(() => {
      expect(screen.getByText(/Infrastructure Overview/i)).toBeInTheDocument();
      expect(screen.getByText('Registered Servers')).toBeInTheDocument();
    });
  });

  it('renders MCP Server Management table with live server records', async () => {
    renderWithProviders(<ServersPage />, '/servers');
    await waitFor(() => {
      expect(screen.getByText('PostgreSQL Production')).toBeInTheDocument();
      expect(screen.getByText('GitHub Enterprise')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Add MCP Server/i })).toBeInTheDocument();
  });

  it('renders Tool Explorer and toggles RAG Hybrid Search mode', async () => {
    renderWithProviders(<ToolExplorerPage />, '/tools');
    await waitFor(() => {
      expect(screen.getByText('Tool Explorer')).toBeInTheDocument();
    });
    const ragBtn = screen.getByRole('button', { name: /RAG Hybrid Search/i });
    fireEvent.click(ragBtn);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /RAG Hybrid Search: On/i })).toBeInTheDocument();
    });
  });

  it('renders Interactive MCP Playground controls', async () => {
    renderWithProviders(<PlaygroundPage />, '/playground');
    await waitFor(() => {
      expect(screen.getByText(/MCP Playground/i)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Submit Execution/i })).toBeInTheDocument();
    });
  });

  it('renders Workflow Builder with validation and template controls', async () => {
    renderWithProviders(<WorkflowBuilderPage />, '/workflows');
    await waitFor(() => {
      expect(screen.getByText('Workflow Builder')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Validate/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Run Workflow/i })).toBeInTheDocument();
    });
  });

  it('renders Pending Approvals with approve/reject controls', async () => {
    renderWithProviders(<ApprovalsPage />, '/approvals');
    await waitFor(() => {
      expect(screen.getByText('apr-701')).toBeInTheDocument();
      expect(screen.getAllByRole('button', { name: /Approve/i }).length).toBeGreaterThan(0);
    });
  });

  it('renders Protocol Inspector with JSON-RPC composer and message timeline', async () => {
    renderWithProviders(<ProtocolInspectorPage />, '/inspector');
    await waitFor(() => {
      expect(screen.getByText('JSON-RPC Composer')).toBeInTheDocument();
      expect(screen.getByText('req-init-001')).toBeInTheDocument();
    });
  });

  it('renders Platform Analytics and Audit Logs with live badge & export button', async () => {
    renderWithProviders(<AnalyticsPage />, '/analytics');
    await waitFor(() => {
      expect(screen.getByText('Platform Analytics')).toBeInTheDocument();
      expect(screen.getByText('Live PostgreSQL Telemetry')).toBeInTheDocument();
    });

    renderWithProviders(<AuditLogsPage />, '/audit-logs');
    await waitFor(() => {
      expect(screen.getByText('Audit Logs')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Export.*CSV/i })).toBeInTheDocument();
    });
  });
});
