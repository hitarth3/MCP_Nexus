import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { authService } from '@/services';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { useDocumentTitle } from '@/hooks';
import { Button } from '@/components/ui/button';

export default function GoogleCallbackPage() {
  useDocumentTitle('Completing Google Sign-In');
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const setSession = useAuthStore((s) => s.setSession);
  const addToast = useUiStore((s) => s.addToast);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const processedRef = useRef(false);

  useEffect(() => {
    if (processedRef.current) return;
    processedRef.current = true;

    const oauthErr = searchParams.get('error');
    if (oauthErr) {
      setErrorMsg(`Google authorization was cancelled or rejected (${oauthErr}).`);
      return;
    }

    const code = searchParams.get('code');
    const state = searchParams.get('state');
    if (!code || !state) {
      setErrorMsg('Missing authorization code or state parameter from Google.');
      return;
    }

    authService
      .completeGoogleOAuth(code, state, `${window.location.origin}/auth/google/callback`)
      .then((res) => {
        setSession(res.session);
        const fallbackHome = res.session.user.role === 'developer' ? '/my-apps' : '/dashboard';
        const returnTo = sessionStorage.getItem('google_oauth_return_to') || fallbackHome;
        sessionStorage.removeItem('google_oauth_return_to');
        addToast({
          title: `Signed in with Google (${res.connectedEmail})`,
          description:
            res.connectedServerIds.length > 0
              ? `Connected ${res.connectedServerIds.length} Google service(s) with your own account.`
              : 'Your Google identity is linked to MCP Nexus.',
          variant: 'success',
        });
        navigate(returnTo, { replace: true });
      })
      .catch((err) => {
        const msg = err instanceof Error ? err.message : 'Unable to complete Google sign-in';
        setErrorMsg(msg);
        addToast({ title: 'Google Sign-In failed', description: msg, variant: 'error' });
      });
  }, [searchParams, setSession, addToast, navigate]);

  if (errorMsg) {
    return (
      <div className="space-y-4">
        <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
        <Button asChild className="w-full" variant="outline">
          <Link to="/login">Back to Sign In</Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center justify-center gap-3 py-8 text-center">
      <Loader2 className="h-6 w-6 animate-spin text-primary" />
      <div className="text-sm font-medium text-foreground">Completing Google Sign-In...</div>
      <p className="text-xs text-muted-foreground">
        Saving your isolated per-user Google credentials securely.
      </p>
    </div>
  );
}
