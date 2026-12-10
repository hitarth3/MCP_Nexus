import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Eye, EyeOff, Lock } from 'lucide-react';
import { serverFormSchema, ServerFormValues } from '@/schemas/serverSchema';
import { CreateServerPayload, HttpAuthType, McpServer } from '@/types';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

interface ServerFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editingServer?: McpServer | null;
  onSubmit: (payload: CreateServerPayload) => Promise<void>;
  isSubmitting?: boolean;
}

export function ServerFormDialog({
  open,
  onOpenChange,
  editingServer,
  onSubmit,
  isSubmitting,
}: ServerFormDialogProps) {
  const [showCredential, setShowCredential] = useState(false);

  const form = useForm<ServerFormValues>({
    resolver: zodResolver(serverFormSchema),
    defaultValues: {
      name: '',
      namespace: '',
      description: '',
      transport: 'stdio',
      protocolVersion: '2025-11-25',
      ownerTeam: 'Core Infrastructure',
      tagsInput: '',
      command: 'uvx',
      argsInput: '',
      envRefsInput: '',
      cwd: '',
      endpointUrl: '',
      authType: 'bearer',
      credentialRef: '',
      timeoutMs: 15000,
      authMode: 'server_credentials',
      authProvider: 'google',
      oauthScopesInput: 'https://www.googleapis.com/auth/gmail.modify, https://www.googleapis.com/auth/gmail.settings.basic',
    },
  });

  useEffect(() => {
    if (editingServer) {
      form.reset({
        name: editingServer.name,
        namespace: editingServer.namespace,
        description: editingServer.description,
        transport: editingServer.transport,
        protocolVersion: editingServer.protocolVersion,
        ownerTeam: editingServer.ownerTeam,
        tagsInput: editingServer.tags.join(', '),
        command: editingServer.stdioConfig?.command ?? '',
        argsInput: editingServer.stdioConfig?.args.join(' ') ?? '',
        envRefsInput: editingServer.stdioConfig
          ? Object.entries(editingServer.stdioConfig.envRefs)
              .map(([k, v]) => `${k}=${v}`)
              .join('\n')
          : '',
        cwd: editingServer.stdioConfig?.cwd ?? '',
        endpointUrl: editingServer.httpConfig?.endpointUrl ?? '',
        authType: editingServer.httpConfig?.authType ?? 'none',
        credentialRef: editingServer.httpConfig?.credentialRef ?? '',
        timeoutMs: editingServer.httpConfig?.timeoutMs ?? 15000,
        authMode: editingServer.authConfig?.mode ?? 'server_credentials',
        authProvider: (editingServer.authConfig?.provider as 'google' | 'atlassian' | undefined) ?? 'google',
        oauthScopesInput:
          editingServer.authConfig?.scopes?.join(', ') ||
          'https://www.googleapis.com/auth/gmail.modify, https://www.googleapis.com/auth/gmail.settings.basic',
      });
    } else {
      form.reset({
        name: '',
        namespace: '',
        description: '',
        transport: 'stdio',
        protocolVersion: '2025-11-25',
        ownerTeam: 'Core Infrastructure',
        tagsInput: '',
        command: 'uvx',
        argsInput: '',
        envRefsInput: '',
        cwd: '',
        endpointUrl: '',
        authType: 'bearer',
        credentialRef: '',
        timeoutMs: 15000,
        authMode: 'server_credentials',
        authProvider: 'google',
        oauthScopesInput: 'https://www.googleapis.com/auth/gmail.modify, https://www.googleapis.com/auth/gmail.settings.basic',
      });
    }
    setShowCredential(false);
  }, [editingServer, open, form]);

  const transport = form.watch('transport');
  const authType = form.watch('authType');
  const authMode = form.watch('authMode') ?? 'server_credentials';
  const authProvider = form.watch('authProvider') ?? 'google';

  const handleSubmit = form.handleSubmit(async (values) => {
    const envRefs: Record<string, string> = {};
    (values.envRefsInput ?? '')
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
      .forEach((line) => {
        const idx = line.indexOf('=');
        if (idx > 0) {
          envRefs[line.slice(0, idx).trim()] = line.slice(idx + 1).trim();
        }
      });

    const payload: CreateServerPayload = {
      name: values.name.trim(),
      namespace: values.namespace.trim(),
      description: values.description.trim(),
      transport: values.transport,
      protocolVersion: values.protocolVersion,
      ownerTeam: values.ownerTeam.trim(),
      tags: (values.tagsInput ?? '')
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean),
      stdioConfig:
        values.transport === 'stdio'
          ? {
              command: values.command?.trim() ?? '',
              args: (values.argsInput ?? '').split(/\s+/).filter(Boolean),
              envRefs,
              cwd: values.cwd?.trim() || undefined,
            }
          : undefined,
      httpConfig:
        values.transport === 'streamable_http'
          ? {
              endpointUrl: values.endpointUrl?.trim() ?? '',
              authType: (values.authType ?? 'none') as HttpAuthType,
              // Stored in memory only during mock session; never persisted to localStorage/sessionStorage
              credentialRef: values.credentialRef?.trim() || undefined,
              timeoutMs: Number(values.timeoutMs ?? 15000),
            }
          : undefined,
      authConfig:
        values.authMode === 'per_user_oauth'
          ? {
              mode: 'per_user_oauth',
              provider: values.authProvider ?? 'google',
              scopes: (values.oauthScopesInput ?? '')
                .split(/[\s,]+/)
                .map((s) => s.trim())
                .filter(Boolean),
            }
          : {
              mode: 'server_credentials',
              provider: null,
              scopes: [],
            },
    };

    await onSubmit(payload);
    onOpenChange(false);
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{editingServer ? `Edit ${editingServer.name}` : 'Register MCP Server'}</DialogTitle>
          <DialogDescription>
            Configure transport settings and protocol metadata. Sensitive credential references are masked and never persisted in browser storage.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          {!editingServer && (
            <div className="rounded-md border border-primary/30 bg-primary/5 p-3 space-y-2">
              <div className="text-[11px] font-medium text-foreground">
                Quick Google OAuth Preset (reuses your Workspace Google OAuth App — no extra OAuth setup needed)
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    form.setValue('name', 'Gmail');
                    form.setValue('namespace', 'gmail');
                    form.setValue('description', 'Gmail search, read, draft, and send MCP server');
                    form.setValue('transport', 'stdio');
                    form.setValue('command', 'npx');
                    form.setValue('argsInput', '-y @gongrzhe/server-gmail-autoauth-mcp');
                    form.setValue('authMode', 'per_user_oauth');
                    form.setValue('authProvider', 'google');
                    form.setValue(
                      'oauthScopesInput',
                      'https://www.googleapis.com/auth/gmail.modify, https://www.googleapis.com/auth/gmail.settings.basic',
                    );
                    form.setValue('tagsInput', 'google, gmail, email');
                  }}
                >
                  Gmail (Per-User Google)
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    form.setValue('name', 'Jira Cloud');
                    form.setValue('namespace', 'jira');
                    form.setValue('description', 'Jira project listing, issue search, creation, and comments');
                    form.setValue('transport', 'stdio');
                    form.setValue('command', 'python3');
                    form.setValue('argsInput', '-m mcp_servers.jira_server');
                    form.setValue('authMode', 'per_user_oauth');
                    form.setValue('authProvider', 'atlassian');
                    form.setValue('oauthScopesInput', 'read:jira-work, write:jira-work, read:jira-user, offline_access');
                    form.setValue('tagsInput', 'atlassian, jira');
                  }}
                >
                  Jira Cloud (Per-User Atlassian)
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    form.setValue('name', 'Google Drive');
                    form.setValue('namespace', 'google-drive');
                    form.setValue('description', 'Per-user Google Drive search & file reader MCP server');
                    form.setValue('transport', 'stdio');
                    form.setValue('authMode', 'per_user_oauth');
                    form.setValue('oauthScopesInput', 'https://www.googleapis.com/auth/drive.readonly');
                    form.setValue('tagsInput', 'google, drive');
                  }}
                >
                  Google Drive Preset
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    form.setValue('name', 'Google Calendar');
                    form.setValue('namespace', 'google-calendar');
                    form.setValue('description', 'Per-user Google Calendar events & scheduling MCP server');
                    form.setValue('transport', 'stdio');
                    form.setValue('authMode', 'per_user_oauth');
                    form.setValue('oauthScopesInput', 'https://www.googleapis.com/auth/calendar.events');
                    form.setValue('tagsInput', 'google, calendar');
                  }}
                >
                  Google Calendar Preset
                </Button>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="srv-name">Server Name</Label>
              <Input id="srv-name" placeholder="PostgreSQL Analytics" {...form.register('name')} />
              {form.formState.errors.name && (
                <p className="text-[11px] text-rose-400">{form.formState.errors.name.message}</p>
              )}
            </div>
            <div className="space-y-1">
              <Label htmlFor="srv-ns">Namespace</Label>
              <Input id="srv-ns" placeholder="pg-analytics" className="font-mono" {...form.register('namespace')} disabled={Boolean(editingServer)} />
              {form.formState.errors.namespace && (
                <p className="text-[11px] text-rose-400">{form.formState.errors.namespace.message}</p>
              )}
            </div>
          </div>

          <div className="space-y-1">
            <Label htmlFor="srv-desc">Description</Label>
            <Input id="srv-desc" placeholder="Read-only analytics database MCP server" {...form.register('description')} />
            {form.formState.errors.description && (
              <p className="text-[11px] text-rose-400">{form.formState.errors.description.message}</p>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <Label>Transport Type</Label>
              <Select
                value={transport}
                onValueChange={(v) => form.setValue('transport', v as 'stdio' | 'streamable_http')}
              >
                <SelectTrigger aria-label="Transport Type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="stdio">STDIO</SelectItem>
                  <SelectItem value="streamable_http">Streamable HTTP</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Protocol Version</Label>
              <Select
                value={form.watch('protocolVersion')}
                onValueChange={(v) => form.setValue('protocolVersion', v)}
              >
                <SelectTrigger aria-label="Protocol Version">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="2025-11-25">2025-11-25 (Latest SDK)</SelectItem>
                  <SelectItem value="2025-06-18">2025-06-18</SelectItem>
                  <SelectItem value="2025-03-26">2025-03-26</SelectItem>
                  <SelectItem value="2024-11-05">2024-11-05</SelectItem>
                  <SelectItem value="2024-10-07">2024-10-07 (Legacy)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="srv-owner">Owner Team</Label>
              <Input id="srv-owner" {...form.register('ownerTeam')} />
            </div>
          </div>

          {transport === 'stdio' ? (
            <div className="space-y-3 rounded-md border border-border bg-secondary/20 p-3">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                STDIO Process Configuration
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="stdio-cmd">Executable Command</Label>
                  <Input id="stdio-cmd" className="font-mono" placeholder="uvx" {...form.register('command')} />
                  {form.formState.errors.command && (
                    <p className="text-[11px] text-rose-400">{form.formState.errors.command.message}</p>
                  )}
                </div>
                <div className="space-y-1">
                  <Label htmlFor="stdio-cwd">Working Directory</Label>
                  <Input id="stdio-cwd" className="font-mono" placeholder="/opt/mcp/servers/postgres" {...form.register('cwd')} />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="stdio-args">Arguments (space-separated)</Label>
                <Input id="stdio-args" className="font-mono" placeholder="mcp-server-postgres --read-only" {...form.register('argsInput')} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="stdio-env">Environment Variable References (KEY=vault://... or env:...)</Label>
                <Textarea
                  id="stdio-env"
                  className="font-mono"
                  placeholder={'PG_CONNECTION_URI=vault://prod/db/ro_uri\nLOG_LEVEL=env:MCP_LOG_LEVEL'}
                  {...form.register('envRefsInput')}
                />
              </div>
            </div>
          ) : (
            <div className="space-y-3 rounded-md border border-border bg-secondary/20 p-3">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Streamable HTTP Configuration
              </div>
              <div className="space-y-1">
                <Label htmlFor="http-url">Endpoint URL</Label>
                <Input id="http-url" className="font-mono" placeholder="https://mcp-gateway.internal/github/mcp" {...form.register('endpointUrl')} />
                {form.formState.errors.endpointUrl && (
                  <p className="text-[11px] text-rose-400">{form.formState.errors.endpointUrl.message}</p>
                )}
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label>Authentication Type</Label>
                  <Select
                    value={authType ?? 'none'}
                    onValueChange={(v) => form.setValue('authType', v as HttpAuthType)}
                  >
                    <SelectTrigger aria-label="Authentication Type">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="bearer">Bearer Token</SelectItem>
                      <SelectItem value="api_key">API Key</SelectItem>
                      <SelectItem value="oauth2_client">OAuth2 Client</SelectItem>
                      <SelectItem value="mtls">Mutual TLS (mTLS)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="http-timeout">Request Timeout (ms)</Label>
                  <Input id="http-timeout" type="number" {...form.register('timeoutMs')} />
                </div>
              </div>
              {authType && authType !== 'none' && (
                <div className="space-y-1">
                  <Label htmlFor="http-cred" className="flex items-center gap-1.5">
                    <Lock className="h-3 w-3 text-amber-400" />
                    Credential Reference (masked, never stored in browser storage)
                  </Label>
                  <div className="flex gap-1.5">
                    <Input
                      id="http-cred"
                      type={showCredential ? 'text' : 'password'}
                      autoComplete="off"
                      className="font-mono"
                      placeholder="vault://eng/github/mcp_pat"
                      {...form.register('credentialRef')}
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="icon"
                      onClick={() => setShowCredential((v) => !v)}
                      aria-label={showCredential ? 'Hide credential' : 'Reveal credential'}
                    >
                      {showCredential ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    </Button>
                  </div>
                  {form.formState.errors.credentialRef && (
                    <p className="text-[11px] text-rose-400">{form.formState.errors.credentialRef.message}</p>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="space-y-2 rounded-md border border-border bg-secondary/20 p-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Developer Credential Mode
            </div>
            <div className="space-y-1">
              <Label>Credential Isolation Mode</Label>
              <Select
                value={authMode}
                onValueChange={(v) =>
                  form.setValue('authMode', v as 'server_credentials' | 'per_user_oauth')
                }
              >
                <SelectTrigger aria-label="Credential Isolation Mode">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="server_credentials">Shared Server Credentials</SelectItem>
                  <SelectItem value="per_user_oauth">Per-User OAuth (Each developer uses their own account)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            {authMode === 'per_user_oauth' && (
              <>
                <div className="space-y-1">
                  <Label>OAuth Provider</Label>
                  <Select
                    value={authProvider}
                    onValueChange={(v) => {
                      const next = v as 'google' | 'atlassian';
                      form.setValue('authProvider', next);
                      if (next === 'atlassian') {
                        form.setValue('oauthScopesInput', 'read:jira-work, write:jira-work, read:jira-user, offline_access');
                      } else {
                        form.setValue(
                          'oauthScopesInput',
                          'https://www.googleapis.com/auth/gmail.modify, https://www.googleapis.com/auth/gmail.settings.basic',
                        );
                      }
                    }}
                  >
                    <SelectTrigger aria-label="OAuth Provider">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="google">Google (Gmail / Drive / Calendar)</SelectItem>
                      <SelectItem value="atlassian">Atlassian (Jira Cloud)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="srv-oauth-scopes">Required OAuth Scopes (comma or space separated)</Label>
                  <Textarea
                    id="srv-oauth-scopes"
                    className="font-mono text-xs"
                    rows={2}
                    {...form.register('oauthScopesInput')}
                  />
                </div>
              </>
            )}
          </div>

          <div className="space-y-1">
            <Label htmlFor="srv-tags">Tags (comma-separated)</Label>
            <Input id="srv-tags" placeholder="database, production, read-only" {...form.register('tagsInput')} />
          </div>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? 'Saving...' : editingServer ? 'Save Changes' : 'Register Server'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
