import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { MessageSquareCode, Sparkles } from 'lucide-react';
import { promptService } from '@/services';
import { McpPrompt } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { ErrorState, PageHeader, TableSkeleton } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

export default function PromptsPage() {
  useDocumentTitle('Prompts');
  const addToast = useUiStore((s) => s.addToast);
  const [selected, setSelected] = useState<McpPrompt | null>(null);
  const [argValues, setArgValues] = useState<Record<string, string>>({});
  const [renderedPreview, setRenderedPreview] = useState<string>('');

  const { data: prompts, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['prompts'],
    queryFn: () => promptService.list(),
  });

  useEffect(() => {
    if (prompts && prompts.length > 0 && !selected) {
      const first = prompts[0];
      setSelected(first);
      setArgValues(Object.fromEntries(first.arguments.map((a) => [a.name, a.defaultValue ?? ''])));
      setRenderedPreview(first.templatePreview);
    }
  }, [prompts, selected]);

  const renderMutation = useMutation({
    mutationFn: () => {
      if (!selected) throw new Error('No prompt selected');
      return promptService.render(selected.id, argValues);
    },
    onSuccess: (res) => {
      setRenderedPreview(res.rendered);
      addToast({ title: 'Prompt rendered', variant: 'success' });
    },
    onError: (err: Error) => addToast({ title: 'Render failed', description: err.message, variant: 'error' }),
  });

  if (isLoading) return <TableSkeleton rows={4} cols={3} />;
  if (isError || !prompts) {
    return <ErrorState message={error instanceof Error ? error.message : 'Failed to load prompts'} onRetry={() => refetch()} />;
  }

  const selectPrompt = (p: McpPrompt) => {
    setSelected(p);
    setArgValues(Object.fromEntries(p.arguments.map((a) => [a.name, a.defaultValue ?? ''])));
    setRenderedPreview(p.templatePreview);
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="MCP Prompts Explorer"
        subtitle="Inspect server-defined prompt templates, configure typed arguments, and preview generated prompts."
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-4 space-y-2">
          {prompts.map((p) => (
            <button
              key={p.id}
              onClick={() => selectPrompt(p)}
              className={`w-full text-left rounded-lg border p-3 transition-colors ${
                selected?.id === p.id ? 'border-primary/50 bg-primary/10' : 'border-border bg-card hover:bg-accent/50'
              }`}
            >
              <div className="flex items-center gap-2">
                <MessageSquareCode className="h-3.5 w-3.5 text-primary shrink-0" />
                <span className="font-mono text-xs font-semibold text-foreground truncate">{p.name}</span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground line-clamp-2">{p.description}</p>
              <div className="mt-2 flex items-center justify-between text-[11px] text-muted-foreground">
                <span>{p.serverName}</span>
                <span>{p.arguments.length} args</span>
              </div>
            </button>
          ))}
        </div>

        <div className="lg:col-span-8">
          {selected && (
            <Card>
              <CardHeader className="flex flex-row items-start justify-between gap-3">
                <div>
                  <CardTitle className="font-mono">{selected.name}</CardTitle>
                  <CardDescription className="mt-1">{selected.description}</CardDescription>
                </div>
                <Badge variant="secondary">{selected.serverName}</Badge>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-3">
                  <div className="text-xs font-semibold">Prompt Arguments</div>
                  {selected.arguments.map((arg) => (
                    <div key={arg.name} className="space-y-1">
                      <Label htmlFor={`prm-${arg.name}`}>
                        {arg.name} {arg.required && <span className="text-rose-400">*</span>}
                      </Label>
                      <Input
                        id={`prm-${arg.name}`}
                        value={argValues[arg.name] ?? ''}
                        onChange={(e) => setArgValues((prev) => ({ ...prev, [arg.name]: e.target.value }))}
                        placeholder={arg.description}
                      />
                      <p className="text-[11px] text-muted-foreground">{arg.description}</p>
                    </div>
                  ))}
                  <Button size="sm" onClick={() => renderMutation.mutate()} disabled={renderMutation.isPending}>
                    <Sparkles className="h-3.5 w-3.5" />
                    Generate Prompt Preview
                  </Button>
                </div>

                <div className="space-y-1.5">
                  <div className="text-xs font-semibold">Generated Prompt Output</div>
                  <pre className="rounded-md border border-border bg-background p-3 font-mono text-xs whitespace-pre-wrap text-foreground">
                    {renderedPreview}
                  </pre>
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
