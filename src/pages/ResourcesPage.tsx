import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bell, BellOff, Database, Eye } from 'lucide-react';
import { resourceService } from '@/services';
import { McpResource } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { formatRelativeTime } from '@/lib/formatters';
import { ErrorState, PageHeader, TableSkeleton } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

export default function ResourcesPage() {
  useDocumentTitle('Resources');
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);
  const [selected, setSelected] = useState<McpResource | null>(null);
  const [readOutput, setReadOutput] = useState<string | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['resources'],
    queryFn: () => resourceService.list(),
  });

  const readMutation = useMutation({
    mutationFn: (id: string) => resourceService.read(id),
    onSuccess: (res) => {
      setReadOutput(res.content);
      addToast({ title: 'Resource read completed', description: res.uri, variant: 'success' });
    },
    onError: (err: Error) => addToast({ title: 'Read failed', description: err.message, variant: 'error' }),
  });

  const subMutation = useMutation({
    mutationFn: (id: string) => resourceService.toggleSubscribe(id),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['resources'] });
      setSelected(res);
      addToast({
        title: res.subscribed ? 'Subscribed to resource updates' : 'Unsubscribed from resource',
        description: res.uri,
        variant: 'default',
      });
    },
    onError: (err: Error) => addToast({ title: 'Subscription error', description: err.message, variant: 'error' }),
  });

  if (isLoading) return <TableSkeleton rows={5} cols={4} />;
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : 'Failed to load resources'} onRetry={() => refetch()} />;
  }

  const activeResource = selected ?? data.resources[0] ?? null;

  return (
    <div className="space-y-4">
      <PageHeader
        title="MCP Resources & Templates"
        subtitle="Browse exposed URIs, read resource payloads, and manage subscriptions where supported by the server."
      />

      <Tabs defaultValue="resources">
        <TabsList>
          <TabsTrigger value="resources">Resources ({data.resources.length})</TabsTrigger>
          <TabsTrigger value="templates">Resource Templates ({data.templates.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="resources" className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="lg:col-span-5 space-y-2">
            {data.resources.map((res) => (
              <button
                key={res.id}
                onClick={() => {
                  setSelected(res);
                  setReadOutput(null);
                }}
                className={`w-full text-left rounded-lg border p-3 transition-colors ${
                  activeResource?.id === res.id
                    ? 'border-primary/50 bg-primary/10'
                    : 'border-border bg-card hover:bg-accent/50'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-foreground">{res.name}</span>
                  <Badge variant="outline" className="font-mono text-[10px]">{res.mimeType}</Badge>
                </div>
                <div className="mt-1 font-mono text-[11px] text-primary truncate">{res.uri}</div>
                <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>{res.serverName}</span>
                  <span>Updated {formatRelativeTime(res.updatedAt)}</span>
                </div>
              </button>
            ))}
          </div>

          <div className="lg:col-span-7">
            {activeResource && (
              <Card>
                <CardHeader className="flex flex-row items-start justify-between gap-3">
                  <div>
                    <CardTitle>{activeResource.name}</CardTitle>
                    <CardDescription className="font-mono mt-1">{activeResource.uri}</CardDescription>
                  </div>
                  <div className="flex items-center gap-2">
                    {activeResource.supportsSubscription && (
                      <Button
                        variant={activeResource.subscribed ? 'secondary' : 'outline'}
                        size="sm"
                        onClick={() => subMutation.mutate(activeResource.id)}
                      >
                        {activeResource.subscribed ? <BellOff className="h-3.5 w-3.5" /> : <Bell className="h-3.5 w-3.5" />}
                        {activeResource.subscribed ? 'Unsubscribe' : 'Subscribe'}
                      </Button>
                    )}
                    <Button size="sm" onClick={() => readMutation.mutate(activeResource.id)}>
                      <Eye className="h-3.5 w-3.5" />
                      Read Resource
                    </Button>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <p className="text-muted-foreground">{activeResource.description}</p>
                  <div className="flex flex-wrap gap-2">
                    <Badge variant="outline">Server: {activeResource.serverName}</Badge>
                    <Badge variant="outline" className="font-mono">MIME: {activeResource.mimeType}</Badge>
                    <Badge variant={activeResource.supportsSubscription ? 'success' : 'secondary'}>
                      {activeResource.supportsSubscription ? 'Subscription Supported' : 'Subscription Unsupported'}
                    </Badge>
                  </div>
                  <div>
                    <div className="font-semibold mb-1.5">Content Preview</div>
                    <pre className="max-h-72 overflow-auto rounded-md border border-border bg-background p-3 font-mono text-[11px] text-foreground whitespace-pre-wrap">
                      {readOutput ?? activeResource.previewContent}
                    </pre>
                  </div>
                </CardContent>
              </Card>
            )}
          </div>
        </TabsContent>

        <TabsContent value="templates" className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
          {data.templates.map((tpl) => (
            <Card key={tpl.id}>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <Database className="h-4 w-4 text-primary" />
                  <CardTitle>{tpl.name}</CardTitle>
                </div>
                <CardDescription className="font-mono pt-1">{tpl.uriTemplate}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <p className="text-muted-foreground">{tpl.description}</p>
                <div className="flex items-center justify-between pt-2">
                  <Badge variant="secondary">{tpl.serverName}</Badge>
                  <Badge variant="outline" className="font-mono">{tpl.mimeType}</Badge>
                </div>
              </CardContent>
            </Card>
          ))}
        </TabsContent>
      </Tabs>
    </div>
  );
}
