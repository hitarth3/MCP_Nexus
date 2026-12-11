import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { AlertTriangle, Play, Plus, ShieldAlert } from 'lucide-react';
import { securityService } from '@/services';
import { accessPolicySchema, AccessPolicyFormValues } from '@/schemas/policySchema';
import { OperationType, RiskLevel, SecurityEvent, UserRole } from '@/types';
import { useDocumentTitle } from '@/hooks';
import { useUiStore } from '@/store/uiStore';
import { formatRelativeTime } from '@/lib/formatters';
import { ErrorState, PageHeader, PermissionGuard, RiskBadge, TableSkeleton } from '@/components/shared';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';

export default function SecurityCenterPage() {
  useDocumentTitle('Security Center');
  const queryClient = useQueryClient();
  const addToast = useUiStore((s) => s.addToast);

  const [policyModalOpen, setPolicyModalOpen] = useState(false);
  const [selectedEvent, setSelectedEvent] = useState<SecurityEvent | null>(null);
  const [simRole, setSimRole] = useState<UserRole>('developer');
  const [simOp, setSimOp] = useState<OperationType>('destructive');
  const [simRisk, setSimRisk] = useState<RiskLevel>('high');
  const [simResult, setSimResult] = useState<{ decision: string; matchedPolicy: string | null } | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['security'],
    queryFn: () => securityService.getOverview(),
  });

  const form = useForm<AccessPolicyFormValues>({
    resolver: zodResolver(accessPolicySchema),
    defaultValues: {
      name: '',
      description: '',
      effect: 'require_approval',
      priority: 20,
      serverPattern: '*',
      toolPattern: '*',
      roles: ['developer'],
      operationTypes: ['write'],
      riskLevels: ['high'],
    },
  });

  const createPolicyMutation = useMutation({
    mutationFn: (values: AccessPolicyFormValues) =>
      securityService.createPolicy({
        name: values.name,
        description: values.description,
        enabled: true,
        effect: values.effect,
        priority: values.priority,
        conditions: {
          serverPattern: values.serverPattern,
          toolPattern: values.toolPattern,
          roles: values.roles,
          operationTypes: values.operationTypes,
          riskLevels: values.riskLevels,
        },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['security'] });
      setPolicyModalOpen(false);
      form.reset();
      addToast({ title: 'Access policy created', variant: 'success' });
    },
  });

  const toggleMutation = useMutation({
    mutationFn: (id: string) => securityService.togglePolicy(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['security'] });
      addToast({ title: 'Policy status updated', variant: 'default' });
    },
  });

  const simulateMutation = useMutation({
    mutationFn: () => securityService.simulate({ role: simRole, operationType: simOp, riskLevel: simRisk }),
    onSuccess: (res) => {
      setSimResult({ decision: res.decision, matchedPolicy: res.matchedPolicy?.name ?? null });
    },
  });

  if (isLoading) return <TableSkeleton rows={5} cols={4} />;
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : 'Failed to load security center'} onRetry={() => refetch()} />;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Security Center"
        subtitle="Manage access policies, RBAC rules, prompt-injection detections, and simulate policy decisions."
        actions={
          <PermissionGuard action="security:write">
            <Button onClick={() => setPolicyModalOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              New Access Policy
            </Button>
          </PermissionGuard>
        }
      />

      <div className="flex items-start gap-2.5 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-700 dark:text-amber-300">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <span>
          <strong>UX-Only Enforcement Notice:</strong> All frontend role checks and policy evaluations shown here are for UI/UX simulation only and must not be treated as real security enforcement. Actual policy enforcement happens in the FastAPI gateway.
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Policies list */}
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle>Access Policies ({data.policies.length})</CardTitle>
            <CardDescription>Evaluated in ascending priority order</CardDescription>
          </CardHeader>
          <CardContent className="divide-y divide-border p-0">
            {data.policies.map((pol) => (
              <div key={pol.id} className="flex items-start justify-between gap-3 p-4 text-xs">
                <div className="space-y-1.5">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-semibold text-foreground">{pol.name}</span>
                    <Badge
                      variant={
                        pol.effect === 'allow' ? 'success' : pol.effect === 'require_approval' ? 'warning' : 'destructive'
                      }
                    >
                      {pol.effect}
                    </Badge>
                    <Badge variant="outline" className="font-mono">priority {pol.priority}</Badge>
                  </div>
                  <p className="text-muted-foreground">{pol.description}</p>
                  <div className="flex flex-wrap gap-1.5 text-[11px] font-mono text-muted-foreground">
                    <span>srv:{pol.conditions.serverPattern}</span>
                    <span>· tool:{pol.conditions.toolPattern}</span>
                    <span>· roles:{pol.conditions.roles.join(',')}</span>
                    <span>· ops:{pol.conditions.operationTypes.join(',')}</span>
                  </div>
                </div>
                <PermissionGuard action="security:write">
                  <Switch checked={pol.enabled} onCheckedChange={() => toggleMutation.mutate(pol.id)} aria-label={`Toggle ${pol.name}`} />
                </PermissionGuard>
              </div>
            ))}
          </CardContent>
        </Card>

        {/* Policy Simulator */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Policy Simulation</CardTitle>
            <CardDescription>Test effective decision for role, operation, and risk conditions</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-1">
              <Label>Actor Role</Label>
              <Select value={simRole} onValueChange={(v) => setSimRole(v as UserRole)}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="administrator">Administrator</SelectItem>
                  <SelectItem value="developer">Developer</SelectItem>
                  <SelectItem value="operator">Operator</SelectItem>
                  <SelectItem value="viewer">Viewer</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label>Operation Type</Label>
                <Select value={simOp} onValueChange={(v) => setSimOp(v as OperationType)}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="read">Read</SelectItem>
                    <SelectItem value="write">Write</SelectItem>
                    <SelectItem value="destructive">Destructive</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Risk Level</Label>
                <Select value={simRisk} onValueChange={(v) => setSimRisk(v as RiskLevel)}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="low">Low</SelectItem>
                    <SelectItem value="medium">Medium</SelectItem>
                    <SelectItem value="high">High</SelectItem>
                    <SelectItem value="critical">Critical</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <Button size="sm" className="w-full" onClick={() => simulateMutation.mutate()}>
              <Play className="h-3.5 w-3.5" />
              Run Policy Simulation
            </Button>
            {simResult && (
              <div className="rounded-md border border-border bg-secondary/30 p-3 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Simulated Outcome:</span>
                  <Badge
                    variant={
                      simResult.decision === 'allow'
                        ? 'success'
                        : simResult.decision === 'require_approval'
                        ? 'warning'
                        : 'destructive'
                    }
                  >
                    {simResult.decision}
                  </Badge>
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Matched Policy: {simResult.matchedPolicy ?? 'Default gateway fallback'}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Security Events */}
      <Card>
        <CardHeader>
          <CardTitle>Security Events & Prompt-Injection Detections</CardTitle>
          <CardDescription>Blocked calls, anomalous inputs, and server trust alerts</CardDescription>
        </CardHeader>
        <CardContent className="divide-y divide-border p-0">
          {data.events.map((ev) => (
            <button
              key={ev.id}
              onClick={() => setSelectedEvent(ev)}
              className="flex w-full items-start justify-between gap-3 p-4 text-left text-xs hover:bg-accent/50 transition-colors"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-3.5 w-3.5 text-rose-400" />
                  <span className="font-semibold text-foreground">{ev.title}</span>
                  <RiskBadge risk={ev.severity} />
                </div>
                <p className="text-muted-foreground">{ev.description}</p>
                <div className="text-[11px] text-muted-foreground">
                  Server: {ev.serverName} · Actor: {ev.actor} · Action: {ev.actionTaken}
                </div>
              </div>
              <span className="text-[11px] text-muted-foreground shrink-0">{formatRelativeTime(ev.timestamp)}</span>
            </button>
          ))}
        </CardContent>
      </Card>

      {/* Event Detail Modal */}
      <Dialog open={Boolean(selectedEvent)} onOpenChange={(open) => !open && setSelectedEvent(null)}>
        <DialogContent className="max-w-lg">
          {selectedEvent && (
            <>
              <DialogHeader>
                <DialogTitle>{selectedEvent.title}</DialogTitle>
                <DialogDescription>{selectedEvent.correlationId} · {selectedEvent.serverName}</DialogDescription>
              </DialogHeader>
              <div className="space-y-2 text-xs">
                <p className="text-muted-foreground">{selectedEvent.description}</p>
                <div><strong>Action Taken:</strong> {selectedEvent.actionTaken}</div>
                <pre className="rounded border border-border bg-background p-2.5 font-mono text-[11px]">
                  {JSON.stringify(selectedEvent.metadata, null, 2)}
                </pre>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* New Policy Modal */}
      <Dialog open={policyModalOpen} onOpenChange={setPolicyModalOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Create Access Policy</DialogTitle>
            <DialogDescription>Define conditions for server, tool, role, operation type, and risk level.</DialogDescription>
          </DialogHeader>
          <form onSubmit={form.handleSubmit((v) => createPolicyMutation.mutate(v))} className="space-y-3">
            <div className="space-y-1">
              <Label htmlFor="pol-name">Policy Name</Label>
              <Input id="pol-name" {...form.register('name')} placeholder="Block untrusted writes" />
            </div>
            <div className="space-y-1">
              <Label htmlFor="pol-desc">Description</Label>
              <Input id="pol-desc" {...form.register('description')} placeholder="Explain policy intent" />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label>Effect</Label>
                <Select value={form.watch('effect')} onValueChange={(v) => form.setValue('effect', v as 'allow' | 'deny' | 'require_approval')}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="allow">Allow</SelectItem>
                    <SelectItem value="require_approval">Require Approval</SelectItem>
                    <SelectItem value="deny">Deny</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="pol-prio">Priority</Label>
                <Input id="pol-prio" type="number" {...form.register('priority')} />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label htmlFor="pol-srv">Server Pattern</Label>
                <Input id="pol-srv" className="font-mono" {...form.register('serverPattern')} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="pol-tool">Tool Pattern</Label>
                <Input id="pol-tool" className="font-mono" {...form.register('toolPattern')} />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setPolicyModalOpen(false)}>Cancel</Button>
              <Button type="submit" disabled={createPolicyMutation.isPending}>Save Policy</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
