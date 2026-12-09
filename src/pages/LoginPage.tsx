import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { CheckCircle2, KeyRound, Mail, ShieldCheck } from 'lucide-react';
import { authService } from '@/services';
import { consumePkceVerifier, startKeycloakPkceLogin } from '@/services/oidcAuth';
import { loginSchema, LoginFormValues } from '@/schemas/authSchema';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { useDocumentTitle } from '@/hooks';
import { GoogleOAuthServiceItem, UserRole } from '@/types';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

export default function LoginPage() {
  useDocumentTitle('Sign In');
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const setSession = useAuthStore((s) => s.setSession);
  const addToast = useUiStore((s) => s.addToast);
  const [submitting, setSubmitting] = useState(false);
  const [showEmailLogin, setShowEmailLogin] = useState(false);
  const [googleConfigured, setGoogleConfigured] = useState(false);
  const [googleServices, setGoogleServices] = useState<GoogleOAuthServiceItem[]>([]);
  const [selectedServiceIds, setSelectedServiceIds] = useState<string[]>([]);

  useEffect(() => {
    authService
      .getGoogleAvailableServices()
      .then((res) => {
        setGoogleConfigured(res.configured);
        setGoogleServices(res.services);
        setSelectedServiceIds(res.services.map((s) => s.serverId));
      })
      .catch(() => {
        setGoogleConfigured(false);
      });
  }, []);

  const toggleServiceSelection = (serverId: string) => {
    setSelectedServiceIds((prev) =>
      prev.includes(serverId) ? prev.filter((id) => id !== serverId) : [...prev, serverId],
    );
  };

  const handleGoogleSignIn = async () => {
    setSubmitting(true);
    try {
      sessionStorage.removeItem('google_oauth_return_to');
      const res = await authService.startGoogleOAuth({
        serverIds: selectedServiceIds,
        redirectUri: `${window.location.origin}/auth/google/callback`,
      });
      window.location.assign(res.authUrl);
    } catch (err) {
      addToast({
        title: 'Unable to start Google Sign-In',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'error',
      });
      setSubmitting(false);
    }
  };

  useEffect(() => {
    const code = searchParams.get('code');
    const verifier = consumePkceVerifier();
    if (code && verifier) {
      setSubmitting(true);
      authService
        .exchangePkceCode(code, verifier, `${window.location.origin}/auth/callback`)
        .then((session) => {
          setSession(session);
          addToast({ title: `Signed in via Keycloak as ${session.user.name}`, variant: 'success' });
          navigate('/dashboard', { replace: true });
        })
        .catch((err) => {
          addToast({ title: 'Keycloak sign-in failed', description: err instanceof Error ? err.message : 'Error', variant: 'error' });
        })
        .finally(() => setSubmitting(false));
    }
  }, [searchParams, setSession, addToast, navigate]);

  const form = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      email: '',
      password: '',
      role: 'administrator',
    },
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setSubmitting(true);
    try {
      const session = await authService.login(values);
      setSession(session);
      addToast({ title: `Signed in as ${session.user.name} (${session.user.role})`, variant: 'success' });
      navigate(session.user.role === 'developer' ? '/my-apps' : '/dashboard');
    } catch (err) {
      addToast({ title: 'Login failed', description: err instanceof Error ? err.message : 'Error', variant: 'error' });
    } finally {
      setSubmitting(false);
    }
  });

  return (
      <div className="space-y-4">
        <div>
          <h1 className="font-display text-xl font-bold tracking-tight text-foreground">Sign in to MCP Nexus</h1>
          <p className="mt-1 text-xs text-muted-foreground">
            Connect once with Google to authorize your workspace MCP apps under your own account.
          </p>
        </div>

        <div className="rounded-xl border border-border bg-secondary/40 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="text-xs font-semibold text-foreground">One-Click Google Sign-In</div>
            {googleServices.length > 0 && (
              <Badge variant="outline" className="text-[10px]">
                {selectedServiceIds.length} of {googleServices.length} selected
              </Badge>
            )}
          </div>
          {googleServices.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] text-muted-foreground">
                Choose the Google apps to authorize automatically with your own account:
              </div>
              <div className="space-y-1.5">
                {googleServices.map((srv) => {
                  const checked = selectedServiceIds.includes(srv.serverId);
                  return (
                    <label
                      key={srv.serverId}
                      className="flex cursor-pointer items-center justify-between rounded-lg border border-border bg-card px-3 py-2 text-xs hover:border-primary/50 transition-colors"
                    >
                      <span className="flex items-center gap-2.5">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleServiceSelection(srv.serverId)}
                          className="h-3.5 w-3.5 rounded border-border accent-primary"
                        />
                        <Mail className="h-3.5 w-3.5 text-primary" />
                        <span className="font-medium text-foreground">{srv.name}</span>
                      </span>
                      {checked && <CheckCircle2 className="h-3.5 w-3.5 text-verdigris" />}
                    </label>
                  );
                })}
              </div>
            </div>
          )}
          <Button
            type="button"
            className="w-full"
            onClick={handleGoogleSignIn}
            disabled={submitting || !googleConfigured}
          >
            {googleConfigured ? 'Continue with Google' : 'Google OAuth Not Configured by Admin'}
          </Button>
        </div>

        <button
          type="button"
          onClick={() => setShowEmailLogin((v) => !v)}
          className="w-full text-center text-xs text-muted-foreground hover:text-foreground underline-offset-4 hover:underline"
        >
          {showEmailLogin ? 'Hide Admin / Email Sign-In' : 'Admin or Enterprise SSO Sign-In →'}
        </button>

        {showEmailLogin && (
          <div className="nexus-page-enter space-y-3 rounded-xl border border-border bg-secondary/20 p-3.5">
            <div className="flex items-start gap-2 rounded-lg border border-primary/25 bg-primary/10 p-2 text-[11px] text-foreground">
              <ShieldCheck className="h-3.5 w-3.5 text-primary mt-0.5 shrink-0" />
              <span>Admin / Service sign-in via Keycloak SSO or dev token.</span>
            </div>

            <Button type="button" variant="outline" className="w-full" onClick={() => startKeycloakPkceLogin()} disabled={submitting}>
              <KeyRound className="h-3.5 w-3.5" />
              Continue with Keycloak SSO (PKCE)
            </Button>

            <form onSubmit={onSubmit} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="login-email">Work Email</Label>
                <Input id="login-email" type="email" {...form.register('email')} />
                {form.formState.errors.email && <p className="text-[11px] text-destructive">{form.formState.errors.email.message}</p>}
              </div>

              <div className="space-y-1">
                <Label htmlFor="login-pass">Password</Label>
                <Input id="login-pass" type="password" {...form.register('password')} />
                {form.formState.errors.password && <p className="text-[11px] text-destructive">{form.formState.errors.password.message}</p>}
              </div>

              <div className="space-y-1">
                <Label>Workspace Role</Label>
                <Select value={form.watch('role')} onValueChange={(v) => form.setValue('role', v as UserRole)}>
                  <SelectTrigger aria-label="Workspace Role"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="administrator">Administrator</SelectItem>
                    <SelectItem value="developer">Developer</SelectItem>
                    <SelectItem value="operator">Operator</SelectItem>
                    <SelectItem value="viewer">Viewer</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? 'Signing in...' : 'Sign In'}
              </Button>
            </form>
          </div>
        )}

        <div className="text-center text-xs text-muted-foreground">
          Have an invitation code?{' '}
          <Link to="/register" className="text-primary font-medium hover:underline">
            Accept Invitation
          </Link>
        </div>
      </div>
  );
}
