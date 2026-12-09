import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { authService } from '@/services';
import { registerSchema, RegisterFormValues } from '@/schemas/authSchema';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { useDocumentTitle } from '@/hooks';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

export default function RegisterPage() {
  useDocumentTitle('Register / Invitation');
  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);
  const addToast = useUiStore((s) => s.addToast);
  const [submitting, setSubmitting] = useState(false);

  const form = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      name: '',
      email: '',
      organization: 'Nexus Cloud Corp',
      inviteCode: 'NX-INV-2026',
      password: '',
      confirmPassword: '',
    },
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setSubmitting(true);
    try {
      const session = await authService.register(values);
      setSession(session);
      addToast({ title: 'Workspace account registered', variant: 'success' });
      navigate('/dashboard');
    } catch (err) {
      addToast({ title: 'Registration failed', description: err instanceof Error ? err.message : 'Error', variant: 'error' });
    } finally {
      setSubmitting(false);
    }
  });

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-base font-semibold text-foreground">Accept Workspace Invitation</h1>
        <p className="mt-1 text-xs text-muted-foreground">Register your MCP Nexus workspace account.</p>
      </div>

      <form onSubmit={onSubmit} className="space-y-3">
        <div className="space-y-1">
          <Label htmlFor="reg-name">Full Name</Label>
          <Input id="reg-name" {...form.register('name')} placeholder="Jordan Park" />
          {form.formState.errors.name && <p className="text-[11px] text-rose-400">{form.formState.errors.name.message}</p>}
        </div>

        <div className="space-y-1">
          <Label htmlFor="reg-email">Work Email</Label>
          <Input id="reg-email" type="email" {...form.register('email')} placeholder="jordan@company.com" />
          {form.formState.errors.email && <p className="text-[11px] text-rose-400">{form.formState.errors.email.message}</p>}
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div className="space-y-1">
            <Label htmlFor="reg-org">Organization</Label>
            <Input id="reg-org" {...form.register('organization')} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="reg-inv">Invite Code</Label>
            <Input id="reg-inv" className="font-mono" {...form.register('inviteCode')} />
          </div>
        </div>

        <div className="space-y-1">
          <Label htmlFor="reg-pass">Password</Label>
          <Input id="reg-pass" type="password" {...form.register('password')} />
          {form.formState.errors.password && <p className="text-[11px] text-rose-400">{form.formState.errors.password.message}</p>}
        </div>

        <div className="space-y-1">
          <Label htmlFor="reg-confirm">Confirm Password</Label>
          <Input id="reg-confirm" type="password" {...form.register('confirmPassword')} />
          {form.formState.errors.confirmPassword && <p className="text-[11px] text-rose-400">{form.formState.errors.confirmPassword.message}</p>}
        </div>

        <Button type="submit" className="w-full" disabled={submitting}>
          {submitting ? 'Creating account...' : 'Create Account'}
        </Button>
      </form>

      <div className="text-center text-xs text-muted-foreground">
        Already registered?{' '}
        <Link to="/login" className="text-primary hover:underline">
          Sign in
        </Link>
      </div>
    </div>
  );
}
