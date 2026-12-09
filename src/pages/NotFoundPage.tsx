import { Link } from 'react-router-dom';
import { Compass } from 'lucide-react';
import { useDocumentTitle } from '@/hooks';
import { Button } from '@/components/ui/button';

export default function NotFoundPage() {
  useDocumentTitle('Not Found');
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center text-center space-y-3 p-6">
      <div className="flex h-11 w-11 items-center justify-center rounded-full border border-border bg-secondary text-muted-foreground">
        <Compass className="h-5 w-5" />
      </div>
      <h1 className="text-lg font-semibold">404 — Route Not Found</h1>
      <p className="max-w-md text-xs text-muted-foreground">
        The requested MCP Nexus control plane route does not exist.
      </p>
      <Button asChild size="sm">
        <Link to="/dashboard">Go to Dashboard</Link>
      </Button>
    </div>
  );
}
