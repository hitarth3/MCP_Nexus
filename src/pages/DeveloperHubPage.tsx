import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Bot,
  Check,
  CheckCircle2,
  Copy,
  KeyRound,
  Lock,
  Mail,
  PlaySquare,
  Server,
  Sparkles,
} from 'lucide-react';
import { authService, serverService } from '@/services';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { useDocumentTitle } from '@/hooks';
import { PageHeader, PageSkeleton } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

export default function DeveloperHubPage() {
  useDocumentTitle('My MCP Apps');
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.session?.user);
  const addToast = useUiStore((s) => s.addToast);
  const [copiedGateway, setCopiedGateway] = useState(false);

  const { data: serversData, isLoading: loadingServers } = useQuery({
    queryKey: ['developer-hub-servers'],
    queryFn: () => serverService.list({ pageSize: 50 }),
  });

  const { data: googleStatus, refetch: refetchGoogleStatus } = useQuery({
    queryKey: ['google-status'],
    queryFn: () => authService.getGoogleStatus(),
  });

  const { data: atlassianStatus, refetch: refetchAtlassianStatus } = useQuery({
    queryKey: ['atlassian-status'],
    queryFn: () => authService.getAtlassianStatus(),
  });

  const servers = (serversData?.items ?? []).filter((s) => s.enabled);
  const googleServers = googleStatus?.servers ?? [];
  const atlassianServers = atlassianStatus?.servers ?? [];

  const connectedAppsCount = servers.filter((srv) => {
    if (srv.authConfig?.mode === 'per_user_oauth' && srv.authConfig.provider === 'google') {
      return Boolean(googleServers.find((g) => g.serverId === srv.id)?.connected);
    }
    if (srv.authConfig?.mode === 'per_user_oauth' && srv.authConfig.provider === 'atlassian') {
      return Boolean(atlassianServers.find((a) => a.serverId === srv.id)?.connected);
    }
    return true;
  }).length;

  const handleConnectGoogle = async (serverIds?: string[]) => {
    try {
      sessionStorage.setItem('google_oauth_return_to', '/my-apps');
      const res = await authService.startGoogleOAuth({
        serverIds: serverIds ?? googleServers.map((s) => s.serverId),
        redirectUri: `${window.location.origin}/auth/google/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to connect Google account',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    }
  };

  const handleDisconnectGoogle = async () => {
    await authService.disconnectGoogle();
    await refetchGoogleStatus();
    addToast({ title: 'Disconnected your Google account', variant: 'default' });
  };

  const handleConnectAtlassian = async (serverIds?: string[]) => {
    try {
      sessionStorage.setItem('atlassian_oauth_return_to', '/my-apps');
      const res = await authService.startAtlassianOAuth({
        serverIds: serverIds ?? atlassianServers.map((s) => s.serverId),
        redirectUri: `${window.location.origin}/auth/atlassian/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to connect Jira account',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    }
  };

  const handleDisconnectAtlassian = async () => {
    await authService.disconnectAtlassian();
    await refetchAtlassianStatus();
    addToast({ title: 'Disconnected your Jira / Atlassian account', variant: 'default' });
  };

  const gatewayUrl = `${window.location.protocol}//${window.location.hostname}:8000/mcp`;
  const handleCopyGateway = async () => {
    await navigator.clipboard?.writeText(gatewayUrl);
    setCopiedGateway(true);
    addToast({ title: 'Copied unified /mcp gateway URL', variant: 'success' });
    setTimeout(() => setCopiedGateway(false), 2000);
  };

  if (loadingServers) return <PageSkeleton />;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Welcome${user?.name ? `, ${user.name}` : ''}`}
        subtitle="Authorize your personal accounts once to unlock every workspace MCP app—no local keys or server configuration needed."
        actions={
          <Button asChild size="sm">
            <Link to="/assistant">
              <Bot className="h-3.5 w-3.5" />
              Open AI Assistant
            </Link>
          </Button>
        }
      />

      {/* Signature Move: Live 3-Step Connection Conduit */}
      <div className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="grid flex-1 grid-cols-1 gap-3 sm:grid-cols-3 sm:items-center">
            <div className="flex items-center gap-3">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-verdigris text-white text-xs font-semibold">
                <Check className="h-3.5 w-3.5" />
              </span>
              <div>
                <div className="text-xs font-semibold text-foreground">Workspace Catalog</div>
                <div className="text-[11px] text-muted-foreground tabular-nums">
                  {servers.length} admin-listed app{servers.length === 1 ? '' : 's'}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <span
                className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                  connectedAppsCount === servers.length && servers.length > 0
                    ? 'bg-verdigris text-white'
                    : 'bg-primary text-primary-foreground'
                }`}
              >
                {connectedAppsCount === servers.length && servers.length > 0 ? (
                  <Check className="h-3.5 w-3.5" />
                ) : (
                  <KeyRound className="h-3.5 w-3.5" />
                )}
              </span>
              <div>
                <div className="text-xs font-semibold text-foreground">Personal Accounts</div>
                <div className="text-[11px] text-muted-foreground tabular-nums">
                  {connectedAppsCount} of {servers.length} ready for you
                </div>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-verdigris text-white text-xs font-semibold">
                <Check className="h-3.5 w-3.5" />
              </span>
              <div>
                <div className="text-xs font-semibold text-foreground">Unified IDE Endpoint</div>
                <div className="text-[11px] text-muted-foreground">Single /mcp gateway online</div>
              </div>
            </div>
          </div>

          <Badge variant="success" className="w-fit shrink-0">
            Per-User Credential Isolation Active
          </Badge>
        </div>

        <div className="mt-4 h-1 w-full overflow-hidden rounded-full bg-secondary">
          <div
            className="nexus-conduit-line h-full rounded-full transition-all duration-500"
            style={{ width: `${servers.length > 0 ? Math.max(15, Math.round((connectedAppsCount / servers.length) * 100)) : 100}%` }}
          />
        </div>
      </div>

      {/* Quick OAuth Account Banners */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {googleServers.length > 0 && (
          <Card className="bg-card">
            <CardHeader className="pb-3">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="space-y-1">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <span className="h-2.5 w-2.5 rounded-full bg-primary shrink-0" />
                    {googleStatus?.connected ? 'Google Account Connected' : 'Connect Your Google Account'}
                  </CardTitle>
                  <CardDescription>
                    {googleStatus?.connected
                      ? `Signed in as ${googleStatus.email}. Gmail & Google tools run strictly under your inbox.`
                      : `One click authorizes ${googleServers.map((s) => s.name).join(', ')} with your own Google account.`}
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    size="sm"
                    variant={googleStatus?.connected ? 'outline' : 'default'}
                    onClick={() => handleConnectGoogle()}
                    disabled={!googleStatus?.configured}
                  >
                    {googleStatus?.connected ? 'Reconnect' : 'Sign in with Google'}
                  </Button>
                  {googleStatus?.connected && (
                    <Button size="sm" variant="ghost" onClick={handleDisconnectGoogle}>
                      Disconnect
                    </Button>
                  )}
                </div>
              </div>
            </CardHeader>
          </Card>
        )}

        {atlassianServers.length > 0 && (
          <Card className="bg-card">
            <CardHeader className="pb-3">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="space-y-1">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <span className="h-2.5 w-2.5 rounded-full bg-amber-600 shrink-0" />
                    {atlassianStatus?.connected
                      ? `Jira Connected (${atlassianStatus.siteName || 'Jira Cloud'})`
                      : 'Connect Your Jira Account'}
                  </CardTitle>
                  <CardDescription>
                    {atlassianStatus?.connected
                      ? `Authenticated as ${atlassianStatus.displayName || atlassianStatus.email} (${atlassianStatus.siteUrl}).`
                      : `Authorize ${atlassianServers.map((s) => s.name).join(', ')} so tickets & comments use your Jira identity.`}
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    size="sm"
                    variant={atlassianStatus?.connected ? 'outline' : 'default'}
                    onClick={() => handleConnectAtlassian()}
                    disabled={!atlassianStatus?.configured}
                  >
                    {atlassianStatus?.connected
                      ? 'Reconnect'
                      : atlassianStatus?.configured
                        ? 'Authorize Jira'
                        : 'Secret Needed (Settings)'}
                  </Button>
                  {atlassianStatus?.connected && (
                    <Button size="sm" variant="ghost" onClick={handleDisconnectAtlassian}>
                      Disconnect
                    </Button>
                  )}
                </div>
              </div>
            </CardHeader>
          </Card>
        )}
      </div>

      {/* App Cards */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-display text-base font-semibold text-foreground">Workspace MCP Apps</h2>
            <p className="text-xs text-muted-foreground">
              Listed by your Workspace Admin. Authorize any personal app once or open it directly.
            </p>
          </div>
          <Badge variant="outline" className="tabular-nums">{servers.length} available</Badge>
        </div>

        {servers.length === 0 ? (
          <Card>
            <CardContent className="py-10 text-center text-xs text-muted-foreground">
              No MCP apps have been added by your administrator yet.
            </CardContent>
          </Card>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {servers.map((srv, idx) => {
              const isPerUserGoogle = srv.authConfig?.mode === 'per_user_oauth' && srv.authConfig?.provider === 'google';
              const isPerUserAtlassian = srv.authConfig?.mode === 'per_user_oauth' && srv.authConfig?.provider === 'atlassian';
              const gState = googleServers.find((g) => g.serverId === srv.id);
              const aState = atlassianServers.find((a) => a.serverId === srv.id);
              const isPerUser = isPerUserGoogle || isPerUserAtlassian;
              const isConnected = isPerUserGoogle
                ? Boolean(gState?.connected)
                : isPerUserAtlassian
                  ? Boolean(aState?.connected)
                  : true;

              return (
                <div
                  key={srv.id}
                  className="nexus-card-frame nexus-stagger-card rounded-xl border border-border bg-card hover:border-primary/45"
                  style={{ animationDelay: `${Math.min(idx, 4) * 45}ms` }}
                >
                  <div className="nexus-card-surface flex h-full flex-col justify-between p-5">
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-3">
                          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-border bg-secondary text-primary">
                            {isPerUserGoogle ? <Mail className="h-4 w-4" /> : <Server className="h-4 w-4" />}
                          </div>
                          <div>
                            <div className="font-display text-sm font-semibold text-foreground">{srv.name}</div>
                            <div className="text-[11px] text-muted-foreground tabular-nums">
                              {srv.toolCount} tools · {isPerUserGoogle ? 'Google OAuth' : isPerUserAtlassian ? 'Atlassian OAuth' : 'Shared Managed'}
                            </div>
                          </div>
                        </div>

                        {isPerUser ? (
                          isConnected ? (
                            <Badge variant="success" className="text-[10px]">
                              <CheckCircle2 className="h-3 w-3 mr-1" />
                              Connected
                            </Badge>
                          ) : (
                            <Badge variant="warning" className="text-[10px]">
                              <Lock className="h-3 w-3 mr-1" />
                              Sign-In Needed
                            </Badge>
                          )
                        ) : (
                          <Badge variant="success" className="text-[10px]">
                            Ready
                          </Badge>
                        )}
                      </div>

                      <p className="mt-3 text-xs text-muted-foreground leading-relaxed">
                        {srv.description || 'Workspace MCP server'}
                      </p>

                      {isPerUserGoogle && isConnected && googleStatus?.email && (
                        <div className="mt-3 rounded-lg border border-border bg-secondary/50 px-2.5 py-1.5 text-[11px] text-muted-foreground">
                          Active inbox: <span className="font-mono text-foreground">{googleStatus.email}</span>
                        </div>
                      )}
                      {isPerUserAtlassian && isConnected && (atlassianStatus?.email || atlassianStatus?.siteName) && (
                        <div className="mt-3 rounded-lg border border-border bg-secondary/50 px-2.5 py-1.5 text-[11px] text-muted-foreground">
                          Site: <span className="font-mono text-foreground">{atlassianStatus.siteName}</span> ·{' '}
                          <span className="font-mono text-foreground">{atlassianStatus.email}</span>
                        </div>
                      )}
                    </div>

                    <div className="mt-4 flex items-center gap-2 pt-2 border-t border-border/70">
                      {isPerUserGoogle && !isConnected ? (
                        <Button
                          size="sm"
                          className="w-full"
                          onClick={() => handleConnectGoogle([srv.id])}
                          disabled={!googleStatus?.configured}
                        >
                          Authorize with Google
                        </Button>
                      ) : isPerUserAtlassian && !isConnected ? (
                        <Button
                          size="sm"
                          className="w-full"
                          onClick={() => handleConnectAtlassian([srv.id])}
                          disabled={!atlassianStatus?.configured}
                        >
                          {atlassianStatus?.configured ? 'Authorize with Jira' : 'Jira OAuth Secret Pending (Settings)'}
                        </Button>
                      ) : (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            className="flex-1"
                            onClick={() => navigate(`/playground?server=${srv.id}`)}
                          >
                            <PlaySquare className="h-3.5 w-3.5" />
                            Use Tools
                          </Button>
                          <Button
                            size="sm"
                            className="flex-1"
                            onClick={() => navigate('/assistant')}
                          >
                            <Sparkles className="h-3.5 w-3.5" />
                            Ask AI
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Committed Espresso Gateway Strip */}
      <div className="flex flex-col gap-3 rounded-xl border border-rail-border bg-rail p-5 text-rail-foreground sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="font-display text-sm font-semibold text-rail-foreground">
            One Gateway URL for Cursor, Claude, or Your IDE
          </div>
          <p className="mt-0.5 text-xs text-rail-muted">
            Connect once—all authorized workspace apps appear automatically under your permissions.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <code className="rounded-lg border border-rail-border bg-rail-active px-3 py-2 font-mono text-xs text-primary">
            {gatewayUrl}
          </code>
          <Button size="sm" variant="secondary" onClick={handleCopyGateway}>
            {copiedGateway ? <Check className="h-3.5 w-3.5 text-verdigris" /> : <Copy className="h-3.5 w-3.5" />}
            {copiedGateway ? 'Copied' : 'Copy URL'}
          </Button>
        </div>
      </div>
    </div>
  );
}
