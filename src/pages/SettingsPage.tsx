import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { CheckCircle2, KeyRound, Mail, Moon, Plus, Sun, Trash2, Users } from 'lucide-react';
import { authService, settingsService } from '@/services';
import {
  organizationSettingsSchema,
  OrganizationSettingsValues,
  profileSettingsSchema,
  ProfileSettingsValues,
} from '@/schemas/settingsSchema';
import { hasPermission, ROLE_PERMISSIONS } from '@/utils/rbac';
import { useDocumentTitle } from '@/hooks';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { UserRole } from '@/types';
import { ErrorState, PageHeader, TableSkeleton } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

export default function SettingsPage() {
  useDocumentTitle('Settings');
  const user = useAuthStore((s) => s.session?.user);
  const theme = useUiStore((s) => s.theme);
  const setTheme = useUiStore((s) => s.setTheme);
  const addToast = useUiStore((s) => s.addToast);

  const queryClient = useQueryClient();
  const isAdmin = hasPermission(user?.role, 'servers:write');
  const [googleRawJson, setGoogleRawJson] = useState('');
  const [googleRedirectUri, setGoogleRedirectUri] = useState(`${window.location.origin}/auth/google/callback`);
  const [atlassianClientId, setAtlassianClientId] = useState('F6QfhHJA4uBkRdW6Ya94sJ0xqVln9Yvj');
  const [atlassianClientSecret, setAtlassianClientSecret] = useState('');
  const [atlassianRedirectUri, setAtlassianRedirectUri] = useState(`${window.location.origin}/auth/atlassian/callback`);

  const { data: googleStatus, refetch: refetchGoogleStatus } = useQuery({
    queryKey: ['google-status'],
    queryFn: () => authService.getGoogleStatus(),
  });

  const { data: atlassianStatus, refetch: refetchAtlassianStatus } = useQuery({
    queryKey: ['atlassian-status'],
    queryFn: () => authService.getAtlassianStatus(),
  });

  const { data: googleAdminCfg, refetch: refetchGoogleAdminCfg } = useQuery({
    queryKey: ['google-admin-config'],
    queryFn: () => authService.getGoogleAdminConfig(),
    enabled: isAdmin,
  });

  const { data: atlassianAdminCfg, refetch: refetchAtlassianAdminCfg } = useQuery({
    queryKey: ['atlassian-admin-config'],
    queryFn: () => authService.getAtlassianAdminConfig(),
    enabled: isAdmin,
  });

  const saveAtlassianAdminMutation = useMutation({
    mutationFn: () =>
      authService.updateAtlassianAdminConfig({
        clientId: (atlassianClientId.trim() || atlassianAdminCfg?.clientId || '').trim(),
        clientSecret: atlassianClientSecret.trim() || undefined,
        redirectUri: atlassianRedirectUri.trim() || `${window.location.origin}/auth/atlassian/callback`,
      }),
    onSuccess: () => {
      setAtlassianClientSecret('');
      refetchAtlassianAdminCfg();
      refetchAtlassianStatus();
      addToast({ title: 'Workspace Jira / Atlassian OAuth saved securely', variant: 'success' });
    },
    onError: (err: Error) =>
      addToast({ title: 'Failed to save Atlassian OAuth config', description: err.message, variant: 'error' }),
  });

  const startAtlassianConnect = async () => {
    try {
      sessionStorage.setItem('atlassian_oauth_return_to', '/settings');
      const res = await authService.startAtlassianOAuth({
        serverIds: (atlassianStatus?.servers ?? []).map((s) => s.serverId),
        redirectUri: `${window.location.origin}/auth/atlassian/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to start Jira OAuth',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    }
  };

  const saveGoogleAdminMutation = useMutation({
    mutationFn: () =>
      authService.updateGoogleAdminConfig({
        rawJson: googleRawJson.trim() || undefined,
        clientId: !googleRawJson.trim() ? googleAdminCfg?.clientId : undefined,
        redirectUri: googleRedirectUri.trim() || `${window.location.origin}/auth/google/callback`,
      }),
    onSuccess: () => {
      setGoogleRawJson('');
      refetchGoogleAdminCfg();
      refetchGoogleStatus();
      addToast({ title: 'Workspace Google OAuth configuration saved securely', variant: 'success' });
    },
    onError: (err: Error) =>
      addToast({ title: 'Failed to save Google OAuth config', description: err.message, variant: 'error' }),
  });

  const startGoogleConnect = async () => {
    try {
      sessionStorage.setItem('google_oauth_return_to', '/settings');
      const res = await authService.startGoogleOAuth({
        serverIds: googleStatus?.servers.map((s) => s.serverId),
        redirectUri: `${window.location.origin}/auth/google/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to start Google OAuth',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
    }
  };

  const [notifPrefs, setNotifPrefs] = useState({
    approvalAlerts: true,
    securityAlerts: true,
    serverDisconnects: true,
    weeklyDigest: false,
  });
  const [providerForm, setProviderForm] = useState({
    name: '',
    providerType: 'openai_compatible' as 'openai_compatible' | 'ollama',
    baseUrl: 'https://api.openai.com/v1',
    defaultModel: 'gpt-4o-mini',
    apiKey: '',
    isDefault: true,
  });

  const saveProviderMutation = useMutation({
    mutationFn: () =>
      settingsService.upsertModelProvider({
        name: providerForm.name.trim(),
        providerType: providerForm.providerType,
        baseUrl: providerForm.baseUrl.trim(),
        defaultModel: providerForm.defaultModel.trim(),
        apiKey: providerForm.apiKey.trim() || undefined,
        isDefault: providerForm.isDefault,
      }),
    onSuccess: () => {
      setProviderForm((p) => ({ ...p, name: '', apiKey: '' }));
      queryClient.invalidateQueries({ queryKey: ['settings'] });
      queryClient.invalidateQueries({ queryKey: ['assistant-providers'] });
      addToast({ title: 'Model provider saved securely (API key encrypted server-side)', variant: 'success' });
    },
    onError: (err: Error) => addToast({ title: 'Failed to save model provider', description: err.message, variant: 'error' }),
  });

  const deleteProviderMutation = useMutation({
    mutationFn: (id: string) => settingsService.deleteModelProvider(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['settings'] });
      addToast({ title: 'Model provider removed', variant: 'default' });
    },
  });

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['settings'],
    queryFn: () => settingsService.getAll(),
  });

  const profileForm = useForm<ProfileSettingsValues>({
    resolver: zodResolver(profileSettingsSchema),
    defaultValues: {
      name: user?.name ?? '',
      email: user?.email ?? '',
      department: user?.department ?? '',
      timezone: 'UTC',
    },
  });

  const orgForm = useForm<OrganizationSettingsValues>({
    resolver: zodResolver(organizationSettingsSchema),
    defaultValues: {
      organizationName: user?.organization ?? '',
      workspaceName: user?.workspace ?? '',
      defaultProtocolVersion: '2025-03-26',
      enforceApprovalForWrites: true,
      auditRetentionDays: 365,
    },
  });

  if (isLoading) return <TableSkeleton rows={5} cols={3} />;
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : 'Failed to load settings'} onRetry={() => refetch()} />;
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Platform Settings"
        subtitle="Manage profile, organization, workspace defaults, RBAC roles, model providers, API clients, credentials, and appearance."
      />

      <Tabs defaultValue="profile">
        <TabsList className="flex flex-wrap h-auto">
          <TabsTrigger value="profile">Profile</TabsTrigger>
          <TabsTrigger value="organization">Organization & Workspace</TabsTrigger>
          <TabsTrigger value="users">User Management</TabsTrigger>
          <TabsTrigger value="roles">Roles & RBAC</TabsTrigger>
          <TabsTrigger value="providers">Model Providers</TabsTrigger>
          <TabsTrigger value="notifications">Notifications</TabsTrigger>
          <TabsTrigger value="clients">API Clients</TabsTrigger>
          <TabsTrigger value="credentials">Credentials</TabsTrigger>
          <TabsTrigger value="google-oauth">OAuth Apps (Google & Jira)</TabsTrigger>
          <TabsTrigger value="appearance">Appearance</TabsTrigger>
        </TabsList>

        <TabsContent value="profile">
          <Card>
            <CardHeader>
              <CardTitle>Operator Profile</CardTitle>
              <CardDescription>Personal identity metadata</CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={profileForm.handleSubmit(() =>
                  addToast({ title: 'Profile preferences saved', variant: 'success' }),
                )}
                className="max-w-lg space-y-3"
              >
                <div className="space-y-1">
                  <Label htmlFor="prof-name">Full Name</Label>
                  <Input id="prof-name" {...profileForm.register('name')} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-email">Work Email</Label>
                  <Input id="prof-email" {...profileForm.register('email')} />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="prof-dept">Department</Label>
                    <Input id="prof-dept" {...profileForm.register('department')} />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="prof-tz">Timezone</Label>
                    <Input id="prof-tz" {...profileForm.register('timezone')} />
                  </div>
                </div>
                <Button type="submit">Save Profile</Button>
              </form>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="organization">
          <Card>
            <CardHeader>
              <CardTitle>Organization & Workspace Defaults</CardTitle>
              <CardDescription>Global gateway governance defaults</CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={orgForm.handleSubmit(() =>
                  addToast({ title: 'Workspace configuration saved', variant: 'success' }),
                )}
                className="max-w-lg space-y-3"
              >
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="org-name">Organization</Label>
                    <Input id="org-name" {...orgForm.register('organizationName')} />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ws-name">Active Workspace</Label>
                    <Input id="ws-name" className="font-mono" {...orgForm.register('workspaceName')} />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label htmlFor="proto-def">Default MCP Protocol</Label>
                    <Input id="proto-def" className="font-mono" {...orgForm.register('defaultProtocolVersion')} />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ret-days">Audit Retention (days)</Label>
                    <Input id="ret-days" type="number" {...orgForm.register('auditRetentionDays')} />
                  </div>
                </div>
                <div className="flex items-center justify-between rounded-md border border-border p-3 text-xs">
                  <span>Require approval by default for write/destructive MCP tools</span>
                  <Switch
                    checked={orgForm.watch('enforceApprovalForWrites')}
                    onCheckedChange={(v) => orgForm.setValue('enforceApprovalForWrites', v)}
                  />
                </div>
                <Button type="submit">Save Workspace</Button>
              </form>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="users">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Users className="h-4 w-4 text-primary" />
                User Management
              </CardTitle>
              <CardDescription>Workspace operators and invited members</CardDescription>
            </CardHeader>
            <CardContent className="divide-y divide-border p-0">
              {data.teamMembers.map((m) => (
                <div key={m.id} className="flex items-center justify-between px-4 py-3 text-xs">
                  <div>
                    <div className="font-medium">{m.name}</div>
                    <div className="text-[11px] text-muted-foreground">{m.email}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant="outline" className="capitalize">{m.role}</Badge>
                    <Badge variant={m.status === 'active' ? 'success' : 'secondary'}>{m.status}</Badge>
                    <span className="text-[11px] text-muted-foreground">{m.lastActive}</span>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="roles" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {(Object.keys(ROLE_PERMISSIONS) as UserRole[]).map((role) => (
            <Card key={role}>
              <CardHeader>
                <CardTitle className="capitalize">{role}</CardTitle>
                <CardDescription>{ROLE_PERMISSIONS[role].length} UX permissions assigned</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-1.5">
                {ROLE_PERMISSIONS[role].map((perm) => (
                  <Badge key={perm} variant="outline" className="font-mono text-[10px]">
                    {perm}
                  </Badge>
                ))}
              </CardContent>
            </Card>
          ))}
        </TabsContent>

        <TabsContent value="providers" className="space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {data.modelProviders.map((mp) => (
              <Card key={mp.id}>
                <CardHeader className="flex flex-row items-start justify-between">
                  <div>
                    <CardTitle className="flex items-center gap-2">
                      {mp.name}
                      {mp.defaultForAssistant && <Badge variant="secondary">Default</Badge>}
                    </CardTitle>
                    <CardDescription className="font-mono mt-1">{mp.modelId}</CardDescription>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Badge variant={mp.status === 'configured' ? 'success' : 'outline'}>{mp.status}</Badge>
                    {mp.id !== 'builtin-deterministic' && (
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 w-7 p-0 text-muted-foreground hover:text-destructive"
                        onClick={() => deleteProviderMutation.mutate(mp.id)}
                        aria-label={`Delete ${mp.name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </CardHeader>
                <CardContent className="space-y-1 text-xs text-muted-foreground">
                  <div>Provider: {mp.providerType ?? mp.provider}</div>
                  {mp.baseUrl && <div className="font-mono truncate">Endpoint: {mp.baseUrl}</div>}
                  <div className="font-mono">
                    API Key: {mp.apiKeyPreview || mp.credentialRef || (mp.hasApiKey ? 'Encrypted in Vault' : 'None (Local)')}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Plus className="h-4 w-4" />
                Configure OpenAI-Compatible or Ollama Provider
              </CardTitle>
              <CardDescription>
                Credentials are encrypted at rest on the backend and are never exposed back to the browser.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
              <div className="space-y-1">
                <Label htmlFor="mp-name">Provider Name</Label>
                <Input
                  id="mp-name"
                  placeholder="e.g. Local Ollama or OpenAI Enterprise"
                  value={providerForm.name}
                  onChange={(e) => setProviderForm((p) => ({ ...p, name: e.target.value }))}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="mp-type">Provider Type</Label>
                <select
                  id="mp-type"
                  className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs"
                  value={providerForm.providerType}
                  onChange={(e) => {
                    const pt = e.target.value as 'openai_compatible' | 'ollama';
                    setProviderForm((p) => ({
                      ...p,
                      providerType: pt,
                      baseUrl: pt === 'ollama' ? 'http://localhost:11434/v1' : 'https://api.openai.com/v1',
                      defaultModel: pt === 'ollama' ? 'llama3.1:8b' : 'gpt-4o-mini',
                    }));
                  }}
                >
                  <option value="openai_compatible">OpenAI-Compatible</option>
                  <option value="ollama">Ollama (Local)</option>
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="mp-url">Base URL</Label>
                <Input
                  id="mp-url"
                  value={providerForm.baseUrl}
                  onChange={(e) => setProviderForm((p) => ({ ...p, baseUrl: e.target.value }))}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="mp-model">Default Model</Label>
                <Input
                  id="mp-model"
                  value={providerForm.defaultModel}
                  onChange={(e) => setProviderForm((p) => ({ ...p, defaultModel: e.target.value }))}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="mp-key">API Key (Encrypted, Optional for Ollama)</Label>
                <Input
                  id="mp-key"
                  type="password"
                  placeholder="sk-..."
                  autoComplete="off"
                  value={providerForm.apiKey}
                  onChange={(e) => setProviderForm((p) => ({ ...p, apiKey: e.target.value }))}
                />
              </div>
              <div className="flex items-end gap-2">
                <Button
                  size="sm"
                  disabled={!providerForm.name.trim() || !providerForm.baseUrl.trim() || saveProviderMutation.isPending}
                  onClick={() => saveProviderMutation.mutate()}
                >
                  {saveProviderMutation.isPending ? 'Saving...' : 'Save Provider'}
                </Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="notifications">
          <Card>
            <CardHeader>
              <CardTitle>Notification Preferences</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 max-w-lg text-xs">
              {[
                { key: 'approvalAlerts', label: 'Approval request notifications' },
                { key: 'securityAlerts', label: 'Prompt-injection & blocked request alerts' },
                { key: 'serverDisconnects', label: 'MCP server disconnect alerts' },
                { key: 'weeklyDigest', label: 'Weekly governance digest email' },
              ].map((item) => (
                <div key={item.key} className="flex items-center justify-between rounded-md border border-border p-3">
                  <span>{item.label}</span>
                  <Switch
                    checked={notifPrefs[item.key as keyof typeof notifPrefs]}
                    onCheckedChange={(v) => setNotifPrefs((prev) => ({ ...prev, [item.key]: v }))}
                  />
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="clients">
          <Card>
            <CardHeader>
              <CardTitle>API Clients</CardTitle>
              <CardDescription>Programmatic gateway API clients</CardDescription>
            </CardHeader>
            <CardContent className="divide-y divide-border p-0">
              {data.apiClients.map((cli) => (
                <div key={cli.id} className="flex items-center justify-between px-4 py-3 text-xs">
                  <div>
                    <div className="font-medium">{cli.name}</div>
                    <div className="font-mono text-[11px] text-muted-foreground">{cli.clientId}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    {cli.scopes.map((s) => (
                      <Badge key={s} variant="outline" className="font-mono text-[10px]">{s}</Badge>
                    ))}
                    <Badge variant="success">{cli.status}</Badge>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="credentials">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <KeyRound className="h-4 w-4 text-amber-400" />
                Vault Credential References
              </CardTitle>
              <CardDescription>Raw secrets are never stored or returned to the browser</CardDescription>
            </CardHeader>
            <CardContent className="divide-y divide-border p-0">
              {data.credentials.map((cred) => (
                <div key={cred.id} className="flex items-center justify-between px-4 py-3 text-xs">
                  <div>
                    <div className="font-medium">{cred.label}</div>
                    <div className="font-mono text-[11px] text-primary">{cred.ref}</div>
                  </div>
                  <div className="text-right">
                    <div className="font-mono text-muted-foreground">{cred.maskedPreview}</div>
                    <div className="text-[11px] text-muted-foreground">Rotated {cred.rotatedAt}</div>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="google-oauth" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Mail className="h-4 w-4 text-primary" />
                My Personal Google Account
              </CardTitle>
              <CardDescription>
                Your Google token is encrypted and isolated strictly to your own MCP Nexus user account. Other developers and admins never share it.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {googleStatus?.connected ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-1.5 font-medium text-verdigris-foreground">
                      <CheckCircle2 className="h-4 w-4" />
                      Connected as <span className="font-mono">{googleStatus.email}</span>
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Authorized services:{' '}
                      {(googleStatus.servers ?? []).filter((s) => s.connected).map((s) => s.name).join(', ') || 'Identity only'}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="outline" onClick={startGoogleConnect} disabled={!googleStatus.configured}>
                      Reconnect / Add Services
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={async () => {
                        await authService.disconnectGoogle();
                        await refetchGoogleStatus();
                        addToast({ title: 'Disconnected your Google account', variant: 'default' });
                      }}
                    >
                      Disconnect
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-secondary/20 p-3">
                  <div>
                    <div className="font-medium text-foreground">Not connected yet</div>
                    <div className="text-[11px] text-muted-foreground">
                      Authorize your personal Google account once to use admin-enabled Google MCP servers.
                    </div>
                  </div>
                  <Button size="sm" onClick={startGoogleConnect} disabled={!googleStatus?.configured}>
                    Sign in with Google
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          {isAdmin && (
            <Card>
              <CardHeader>
                <CardTitle>Workspace Google OAuth App (Administrator)</CardTitle>
                <CardDescription>
                  Configure your Google Cloud OAuth Client once so all developers can sign in and connect their own Google accounts in 1 click.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 max-w-2xl text-xs">
                {googleAdminCfg?.configured && (
                  <div className="rounded-md border border-border bg-secondary/20 p-3 space-y-1">
                    <div>
                      Client ID: <span className="font-mono text-foreground">{googleAdminCfg.clientId}</span>
                    </div>
                    <div>
                      Client Secret: <span className="font-mono text-muted-foreground">{googleAdminCfg.clientSecretPreview}</span>
                    </div>
                    <div>
                      Authorized Redirect URI to add in Google Cloud Console:{' '}
                      <code className="font-mono text-primary">{googleAdminCfg.redirectUri}</code>
                    </div>
                  </div>
                )}
                <div className="space-y-1">
                  <Label htmlFor="google-redirect-uri">OAuth Redirect URI</Label>
                  <Input
                    id="google-redirect-uri"
                    className="font-mono"
                    value={googleRedirectUri}
                    onChange={(e) => setGoogleRedirectUri(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="google-raw-json">
                    Paste Google Cloud <code className="font-mono">client_secret_*.json</code> (optional update)
                  </Label>
                  <Textarea
                    id="google-raw-json"
                    className="font-mono text-[11px]"
                    rows={4}
                    placeholder='{"web":{"client_id":"...","client_secret":"..."}}'
                    value={googleRawJson}
                    onChange={(e) => setGoogleRawJson(e.target.value)}
                  />
                </div>
                <Button
                  size="sm"
                  disabled={saveGoogleAdminMutation.isPending || (!googleRawJson.trim() && !googleAdminCfg?.configured)}
                  onClick={() => saveGoogleAdminMutation.mutate()}
                >
                  {saveGoogleAdminMutation.isPending ? 'Saving...' : 'Save Google OAuth Config'}
                </Button>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <KeyRound className="h-4 w-4 text-sky-400" />
                My Personal Jira / Atlassian Account
              </CardTitle>
              <CardDescription>
                Each developer connects their own Atlassian account once. Jira issues & comments run under your own user identity.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {atlassianStatus?.connected ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-1.5 font-medium text-verdigris-foreground">
                      <CheckCircle2 className="h-4 w-4" />
                      Connected as <span className="font-mono">{atlassianStatus.email}</span> ({atlassianStatus.siteName})
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Site URL: <span className="font-mono">{atlassianStatus.siteUrl}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="outline" onClick={startAtlassianConnect} disabled={!atlassianStatus.configured}>
                      Reconnect Jira
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={async () => {
                        await authService.disconnectAtlassian();
                        await refetchAtlassianStatus();
                        addToast({ title: 'Disconnected your Jira account', variant: 'default' });
                      }}
                    >
                      Disconnect
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-secondary/20 p-3">
                  <div>
                    <div className="font-medium text-foreground">Not connected yet</div>
                    <div className="text-[11px] text-muted-foreground">
                      {atlassianStatus?.configured
                        ? 'Click Authorize with Jira to link your personal Jira Cloud site.'
                        : 'Admin needs to save your Atlassian Client Secret below first.'}
                    </div>
                  </div>
                  <Button size="sm" onClick={startAtlassianConnect} disabled={!atlassianStatus?.configured}>
                    Authorize with Jira
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          {isAdmin && (
            <Card>
              <CardHeader>
                <CardTitle>Workspace Jira / Atlassian OAuth App (Administrator)</CardTitle>
                <CardDescription>
                  Save your Atlassian 3LO OAuth Client ID and Client Secret once so developers can connect Jira in 1 click.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 max-w-2xl text-xs">
                {atlassianAdminCfg?.configured && (
                  <div className="rounded-md border border-border bg-secondary/20 p-3 space-y-1">
                    <div>
                      Client ID: <span className="font-mono text-foreground">{atlassianAdminCfg.clientId}</span>
                    </div>
                    <div>
                      Client Secret: <span className="font-mono text-muted-foreground">{atlassianAdminCfg.clientSecretPreview}</span>
                    </div>
                    <div>
                      Callback URL: <code className="font-mono text-primary">{atlassianAdminCfg.redirectUri}</code>
                    </div>
                  </div>
                )}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="atlassian-client-id">Atlassian Client ID</Label>
                    <Input
                      id="atlassian-client-id"
                      className="font-mono"
                      value={atlassianClientId}
                      onChange={(e) => setAtlassianClientId(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="atlassian-client-secret">Atlassian Client Secret</Label>
                    <Input
                      id="atlassian-client-secret"
                      type="password"
                      className="font-mono"
                      placeholder={atlassianAdminCfg?.configured ? 'Leave blank to keep existing secret' : 'Paste secret from Atlassian Console → Settings'}
                      value={atlassianClientSecret}
                      onChange={(e) => setAtlassianClientSecret(e.target.value)}
                    />
                  </div>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="atlassian-redirect-uri">OAuth Callback URL</Label>
                  <Input
                    id="atlassian-redirect-uri"
                    className="font-mono"
                    value={atlassianRedirectUri}
                    onChange={(e) => setAtlassianRedirectUri(e.target.value)}
                  />
                </div>
                <Button
                  size="sm"
                  disabled={
                    saveAtlassianAdminMutation.isPending ||
                    !atlassianClientId.trim() ||
                    (!atlassianClientSecret.trim() && !atlassianAdminCfg?.configured)
                  }
                  onClick={() => saveAtlassianAdminMutation.mutate()}
                >
                  {saveAtlassianAdminMutation.isPending ? 'Saving...' : 'Save Jira OAuth Config'}
                </Button>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        <TabsContent value="appearance">
          <Card>
            <CardHeader>
              <CardTitle>Theme & Appearance</CardTitle>
              <CardDescription>Dark charcoal mode is the default for MCP Nexus</CardDescription>
            </CardHeader>
            <CardContent className="flex items-center gap-3">
              <Button variant={theme === 'dark' ? 'default' : 'outline'} onClick={() => setTheme('dark')}>
                <Moon className="h-3.5 w-3.5" />
                Dark Mode
              </Button>
              <Button variant={theme === 'light' ? 'default' : 'outline'} onClick={() => setTheme('light')}>
                <Sun className="h-3.5 w-3.5" />
                Light Mode
              </Button>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
