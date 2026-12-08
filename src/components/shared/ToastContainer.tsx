import { AnimatePresence, motion } from 'framer-motion';
import { AlertCircle, CheckCircle2, Info, X, AlertTriangle } from 'lucide-react';
import { useUiStore } from '@/store/uiStore';
import { cn } from '@/lib/cn';

export function ToastContainer() {
  const toasts = useUiStore((s) => s.toasts);
  const dismissToast = useUiStore((s) => s.dismissToast);

  return (
    <div className="fixed bottom-4 right-4 z-[60] flex w-full max-w-xs flex-col gap-2 pointer-events-none">
      <AnimatePresence>
        {toasts.map((toast) => {
          const Icon =
            toast.variant === 'success'
              ? CheckCircle2
              : toast.variant === 'error'
              ? AlertCircle
              : toast.variant === 'warning'
              ? AlertTriangle
              : Info;
          return (
            <motion.div
              key={toast.id}
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 8 }}
              transition={{ duration: 0.16 }}
              className={cn(
                'pointer-events-auto flex items-start gap-2.5 rounded-lg border bg-card p-3 shadow-lg',
                toast.variant === 'error' && 'border-rose-500/40',
                toast.variant === 'warning' && 'border-amber-500/40',
                toast.variant === 'success' && 'border-emerald-500/40',
              )}
            >
              <Icon
                className={cn(
                  'mt-0.5 h-4 w-4 shrink-0',
                  toast.variant === 'success' && 'text-emerald-400',
                  toast.variant === 'error' && 'text-rose-400',
                  toast.variant === 'warning' && 'text-amber-400',
                  (!toast.variant || toast.variant === 'default') && 'text-primary',
                )}
              />
              <div className="min-w-0 flex-1">
                <p className="text-xs font-medium text-foreground">{toast.title}</p>
                {toast.description && <p className="mt-0.5 text-[11px] text-muted-foreground">{toast.description}</p>}
              </div>
              <button
                onClick={() => dismissToast(toast.id)}
                className="rounded p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
