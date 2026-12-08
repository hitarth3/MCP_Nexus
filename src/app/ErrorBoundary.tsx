import React from 'react';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';

interface ErrorBoundaryState {
  hasError: boolean;
  error?: Error;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, ErrorBoundaryState> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, error };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen flex-col items-center justify-center bg-background p-6 text-center">
          <AlertTriangle className="mb-3 h-7 w-7 text-rose-400" />
          <h1 className="text-base font-semibold text-foreground">Unexpected Interface Error</h1>
          <p className="mt-1 max-w-md text-xs text-muted-foreground">
            {this.state.error?.message || 'A rendering error occurred in MCP Nexus.'}
          </p>
          <Button
            size="sm"
            className="mt-4"
            onClick={() => {
              this.setState({ hasError: false, error: undefined });
              window.location.assign('/dashboard');
            }}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Reload Control Plane
          </Button>
        </div>
      );
    }
    return this.props.children;
  }
}
