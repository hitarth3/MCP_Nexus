import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Info, Plus, Search, ShieldCheck } from 'lucide-react';
import { registryService, serverService } from '@/services';
import { CreateServerPayload, RegistryTemplate } from '@/types';
import { useDebounce, useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { ServerFormDialog } from '@/features/servers/ServerFormDialog';

export default function RegistryPage() {
  useDocumentTitle('Server Registry');
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);

  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');
  const [transport, setTransport] = useState('all');
  const [selectedTemplate, setSelectedTemplate] = useState<RegistryTemplate | null>(null);
  const [customModalOpen, setCustomModalOpen] = useState(false);

  const debouncedSearch = useDebounce(search, 200);

  const { data: templates, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['registry', debouncedSearch, category, transport],
    queryFn: () => registryService.listTemplates({ search: debouncedSearch, category, transport }),
  });

  const registerMutation = useMutation({
    mutationFn: (payload: CreateServerPayload) => serverService.create(payload),
    onSuccess: (srv) => {
      queryClient.invalidateQueries({ queryKey: ['servers'] });
      addToast({
        title: `Registered ${srv.name}`,
        description: 'Added to your workspace MCP server inventory.',
        variant: 'success',
      });
      setSelectedTemplate(null);
    },
    onError: (err: Error) => {
      addToast({ title: 'Registration failed', description: err.message, variant: 'error' });
    },
  });

  const handleRegisterFromTemplate = (tpl: RegistryTemplate) => {
    const suffix = Math.floor(100 + Math.random() * 899);
    registerMutation.mutate({
      name: `${tpl.name} (${suffix})`,
      namespace: `${tpl.slug}-${suffix}`,
      description: tpl.description,
      transport: tpl.defaultTransport,
      protocolVersion: '2025-11-25',
      ownerTeam: 'Platform Engineering',
      tags: [tpl.category.toLowerCase(), 'from-template'],
      stdioConfig:
        tpl.defaultTransport === 'stdio'
          ? {
              command: tpl.defaultCommand ?? 'uvx',
              args: tpl.defaultArgs ?? [tpl.slug],
              envRefs: Object.fromEntries(tpl.requiredCredentials.map((c) => [c, `env:${c}`])),
            }
          : undefined,
      httpConfig:
        tpl.defaultTransport === 'streamable_http'
          ? {
              endpointUrl: tpl.defaultEndpoint ?? `https://mcp-gateway.internal/${tpl.slug}/mcp`,
              authType: tpl.requiredCredentials.length ? 'bearer' : 'none',
              credentialRef: tpl.requiredCredentials[0] ? `vault://templates/${tpl.slug}` : undefined,
              timeoutMs: 15000,
            }
          : undefined,
    });
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="MCP Server Registry"
        subtitle="Discover curated server templates, inspect integration prerequisites, and register custom MCP servers."
        badge={<Badge variant="outline">Verified Registry Templates</Badge>}
        actions={
          <Button onClick={() => setCustomModalOpen(true)}>
            <Plus className="h-3.5 w-3.5" />
            Register Custom Server
          </Button>
        }
      />

      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
        <div className="relative flex-1 max-w-sm">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search registry templates..."
            className="pl-8"
          />
        </div>
        <Select value={category} onValueChange={setCategory}>
          <SelectTrigger className="w-44" aria-label="Filter by category">
            <SelectValue placeholder="Category" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Categories</SelectItem>
            <SelectItem value="Database">Database</SelectItem>
            <SelectItem value="Developer Tools">Developer Tools</SelectItem>
            <SelectItem value="Filesystem">Filesystem</SelectItem>
            <SelectItem value="API & Integration">API & Integration</SelectItem>
            <SelectItem value="Infrastructure">Infrastructure</SelectItem>
            <SelectItem value="Observability">Observability</SelectItem>
            <SelectItem value="Analytics">Analytics</SelectItem>
            <SelectItem value="Documents">Documents</SelectItem>
          </SelectContent>
        </Select>
        <Select value={transport} onValueChange={setTransport}>
          <SelectTrigger className="w-40" aria-label="Filter by transport">
            <SelectValue placeholder="Transport" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Transports</SelectItem>
            <SelectItem value="stdio">STDIO</SelectItem>
            <SelectItem value="streamable_http">Streamable HTTP</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {isLoading ? (
        <TableSkeleton rows={4} cols={3} />
      ) : isError ? (
        <ErrorState message={error instanceof Error ? error.message : 'Failed to load registry'} onRetry={() => refetch()} />
      ) : !templates || templates.length === 0 ? (
        <EmptyState title="No templates match your filters" />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {templates.map((tpl) => (
            <Card key={tpl.id} className="flex flex-col justify-between">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <CardTitle>{tpl.name}</CardTitle>
                    <CardDescription className="mt-1">{tpl.category} · {tpl.version}</CardDescription>
                  </div>
                  <Badge
                    variant={
                      tpl.trustStatus === 'verified' || tpl.trustStatus === 'curated_template'
                        ? 'default'
                        : tpl.trustStatus === 'community_template'
                        ? 'secondary'
                        : 'outline'
                    }
                  >
                    <ShieldCheck className="h-3 w-3" />
                    {tpl.trustStatus === 'verified' || tpl.trustStatus === 'curated_template'
                      ? 'Curated Template'
                      : tpl.trustStatus === 'community_template'
                      ? 'Community'
                      : 'Custom'}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 flex-1 flex flex-col justify-between">
                <div className="space-y-2.5">
                  <p className="text-xs text-muted-foreground">{tpl.description}</p>
                  <div className="flex flex-wrap gap-1">
                    {tpl.supportedTransports.map((tr) => (
                      <Badge key={tr} variant="outline" className="font-mono text-[10px]">
                        {tr}
                      </Badge>
                    ))}
                    {tpl.installedInWorkspace && (
                      <Badge variant="success" className="text-[10px]">
                        <CheckCircle2 className="h-3 w-3" />
                        Registered in Workspace
                      </Badge>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between border-t border-border pt-3">
                  <Button variant="ghost" size="sm" onClick={() => setSelectedTemplate(tpl)}>
                    <Info className="h-3.5 w-3.5" />
                    Requirements
                  </Button>
                  <Button size="sm" onClick={() => handleRegisterFromTemplate(tpl)} disabled={registerMutation.isPending}>
                    Register Server
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={Boolean(selectedTemplate)} onOpenChange={(open) => !open && setSelectedTemplate(null)}>
        <DialogContent className="max-w-lg">
          {selectedTemplate && (
            <>
              <DialogHeader>
                <DialogTitle>{selectedTemplate.name}</DialogTitle>
                <DialogDescription>{selectedTemplate.maintainer} · {selectedTemplate.version}</DialogDescription>
              </DialogHeader>
              <div className="space-y-3 text-xs">
                <p className="text-muted-foreground">{selectedTemplate.description}</p>
                <div>
                  <div className="font-semibold text-foreground mb-1">Integration Prerequisites</div>
                  <ul className="list-disc pl-4 space-y-1 text-muted-foreground">
                    {selectedTemplate.prerequisites.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <div className="font-semibold text-foreground mb-1">Required Credentials</div>
                  {selectedTemplate.requiredCredentials.length === 0 ? (
                    <span className="text-muted-foreground">None</span>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {selectedTemplate.requiredCredentials.map((c) => (
                        <Badge key={c} variant="outline" className="font-mono">{c}</Badge>
                      ))}
                    </div>
                  )}
                </div>
                <div>
                  <div className="font-semibold text-foreground mb-1">Sample Tools Exposed</div>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedTemplate.sampleTools.map((t) => (
                      <Badge key={t} variant="secondary" className="font-mono">{t}</Badge>
                    ))}
                  </div>
                </div>
              </div>
              <DialogFooter>
                <Button variant="outline" onClick={() => setSelectedTemplate(null)}>
                  Close
                </Button>
                <Button onClick={() => handleRegisterFromTemplate(selectedTemplate)} disabled={registerMutation.isPending}>
                  Register Server
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ServerFormDialog
        open={customModalOpen}
        onOpenChange={setCustomModalOpen}
        isSubmitting={registerMutation.isPending}
        onSubmit={async (payload) => {
          await registerMutation.mutateAsync(payload);
        }}
      />
    </div>
  );
}
