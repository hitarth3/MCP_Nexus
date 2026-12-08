import React, { Suspense } from 'react';
import { useUiStore } from '@/store/uiStore';
import { cn } from '@/lib/cn';

const MonacoEditor = React.lazy(() => import('@monaco-editor/react'));

interface JsonEditorProps {
  value: string;
  onChange?: (value: string) => void;
  readOnly?: boolean;
  height?: string | number;
  language?: string;
  className?: string;
  ariaLabel?: string;
}

export function JsonEditor({
  value,
  onChange,
  readOnly = false,
  height = 240,
  language = 'json',
  className,
  ariaLabel = 'JSON editor',
}: JsonEditorProps) {
  const theme = useUiStore((s) => s.theme);
  const isJsdom = typeof navigator !== 'undefined' && navigator.userAgent.includes('jsdom');

  if (isJsdom) {
    return (
      <textarea
        aria-label={ariaLabel}
        readOnly={readOnly}
        value={value}
        onChange={(e) => onChange?.(e.target.value)}
        style={{ height }}
        className={cn(
          'w-full rounded-md border border-border bg-background p-2.5 font-mono text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring',
          className,
        )}
      />
    );
  }

  return (
    <div className={cn('overflow-hidden rounded-md border border-border bg-background', className)} style={{ height }}>
      <Suspense
        fallback={
          <textarea
            aria-label={ariaLabel}
            readOnly={readOnly}
            value={value}
            onChange={(e) => onChange?.(e.target.value)}
            className="h-full w-full resize-none bg-background p-2.5 font-mono text-xs text-foreground focus:outline-none"
          />
        }
      >
        <MonacoEditor
          height="100%"
          language={language}
          value={value}
          theme={theme === 'dark' ? 'vs-dark' : 'light'}
          onChange={(val) => onChange?.(val ?? '')}
          options={{
            readOnly,
            minimap: { enabled: false },
            fontSize: 12,
            fontFamily: 'JetBrains Mono, monospace',
            lineNumbersMinChars: 3,
            scrollBeyondLastLine: false,
            wordWrap: 'on',
            padding: { top: 8, bottom: 8 },
            automaticLayout: true,
          }}
        />
      </Suspense>
    </div>
  );
}
