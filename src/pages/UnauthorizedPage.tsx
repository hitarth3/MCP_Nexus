import { Link } from 'react-router-dom';
import { ShieldOff } from 'lucide-react';
import { useDocumentTitle } from '@/hooks';
import { Button } from '@/components/ui/button';

export default function UnauthorizedPage() {
  useDocumentTitle('Unauthorized');
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center text-center space-y-3 p-6">
      <div className="flex h-11 w-11 items-center justify-center rounded-full border border-rose-500/30 bg-rose-500/10 text-rose-400">
        <ShieldOff className="h-5 w-5" />
      </div>
      <h1 className="text-lg font-semibold">403 — Access Restricted</h1>
      <p className="max-w-md text-xs text-muted-foreground">
        Your current workspace role does not have permission to access this view. Request elevated access from a workspace administrator.
      </p>
      <Button asChild size="sm">
        <Link to="/dashboard">Return to Dashboard</Link>
      </Button>
    </div>
  );
}
