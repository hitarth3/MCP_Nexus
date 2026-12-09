import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { authService } from '@/services';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { useDocumentTitle } from '@/hooks';
import { Button } from '@/components/ui/button';

export default function AtlassianCallbackPage() {
  useDocumentTitle('Connecting Jira / Atlassian');
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const userRole = useAuthStore((s) => s.session?.user?.role);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const addToast = useUiStore((s) => s.addToast);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const processedRef = useRef(false);

  useEffect(() => {
    if (processedRef.current) return;
    processedRef.current = true;

    if (!isAuthenticated) {
      setErrorMsg('Please sign in to MCP Nexus first before connecting your Jira account.');
      return;
    }

    const oauthErr = searchParams.get('error');
    if (oauthErr) {
      setErrorMsg(`Atlassian authorization was cancelled or rejected (${oauthErr}).`);
      return;
    }

    const code = searchParams.get('code');
    const state = searchParams.get('state');
    if (!code || !state) {
      setErrorMsg('Missing authorization code or state parameter from Atlassian.');
      return;
    }

    authService
      .completeAtlassianOAuth(code, state, `${window.location.origin}/auth/atlassian/callback`)
      .then((res) => {
        const fallbackHome = userRole === 'developer' ? '/my-apps' : '/servers';
        const returnTo = sessionStorage.getItem('atlassian_oauth_return_to') || fallbackHome;
        sessionStorage.removeItem('atlassian_oauth_return_to');
        addToast({
          title: `Jira connected (${res.siteName || res.connectedEmail})`,
          description: `Authenticated as ${res.displayName} (${res.connectedEmail}).`,
          variant: 'success',
        });
        navigate(returnTo, { replace: true });
      })
      .catch((err) => {
        const msg = err instanceof Error ? err.message : 'Unable to complete Jira authorization';
        setErrorMsg(msg);
        addToast({ title: 'Jira connection failed', description: msg, variant: 'error' });
      });
  }, [searchParams, isAuthenticated, userRole, addToast, navigate]);

  if (errorMsg) {
    return (
      <div className="space-y-4">
        <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
        <Button asChild className="w-full" variant="outline">
          <Link to={isAuthenticated ? '/my-apps' : '/login'}>
            {isAuthenticated ? 'Back to My Apps' : 'Back to Sign In'}
          </Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center justify-center gap-3 py-8 text-center">
      <Loader2 className="h-6 w-6 animate-spin text-primary" />
      <div className="text-sm font-medium text-foreground">Connecting your Jira Cloud account...</div>
      <p className="text-xs text-muted-foreground">
        Saving your isolated per-user Atlassian credentials securely.
      </p>
    </div>
  );
}
