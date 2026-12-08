import { Outlet } from 'react-router-dom';
import { CheckCircle2, KeyRound, ShieldCheck } from 'lucide-react';
import { NexusLogo } from '@/assets/Logo';

export function AuthLayout() {
  return (
    <div className="min-h-screen bg-background text-foreground grid lg:grid-cols-12">
      <aside className="hidden lg:flex lg:col-span-5 flex-col justify-between bg-rail text-rail-foreground p-10 border-r border-rail-border">
        <NexusLogo tone="rail" />

        <div className="space-y-6 max-w-md">
          <h2 className="font-display text-3xl font-bold tracking-tight leading-tight text-rail-foreground">
            One sign-in for every approved workspace tool.
          </h2>
          <p className="text-sm text-rail-muted leading-relaxed">
            Your Workspace Admin registers the MCP servers once. You authorize with your own Google or Atlassian account—so your inbox and tickets always stay yours.
          </p>

          <div className="space-y-3 pt-2 text-xs">
            <div className="flex items-start gap-3 rounded-xl border border-rail-border bg-rail-active/80 p-3.5">
              <KeyRound className="h-4 w-4 text-primary shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-rail-foreground">Your own credentials, isolated</div>
                <div className="text-rail-muted mt-0.5">Tokens are encrypted per developer—never shared with teammates or admins.</div>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-xl border border-rail-border bg-rail-active/80 p-3.5">
              <CheckCircle2 className="h-4 w-4 text-verdigris shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-rail-foreground">One /mcp endpoint for your IDE</div>
                <div className="text-rail-muted mt-0.5">Connect Cursor or Claude once instead of maintaining per-tool local configs.</div>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-xl border border-rail-border bg-rail-active/80 p-3.5">
              <ShieldCheck className="h-4 w-4 text-primary shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-rail-foreground">Built-in safety & approvals</div>
                <div className="text-rail-muted mt-0.5">Sensitive writes pass schema checks and RBAC policies automatically.</div>
              </div>
            </div>
          </div>
        </div>

        <p className="text-[11px] text-rail-muted">
          MCP Nexus · Per-User OAuth & Unified Gateway
        </p>
      </aside>

      <main className="lg:col-span-7 flex flex-col items-center justify-center p-6 sm:p-10">
        <div className="mb-6 lg:hidden">
          <NexusLogo />
        </div>
        <div className="nexus-page-enter w-full max-w-md rounded-xl border border-border bg-card p-6 sm:p-7">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
