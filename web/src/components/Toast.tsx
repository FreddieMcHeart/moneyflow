import { useEffect } from 'react';

// The kit toast: a status line with one action. It dismisses itself after a few seconds.
export function Toast({ message, actionLabel, onAction, onDismiss, busy = false }: { message: string; actionLabel: string; onAction: () => void; onDismiss: () => void; busy?: boolean }) {
  useEffect(() => {
    const t = setTimeout(onDismiss, 8000);
    return () => clearTimeout(t);
  }, [onDismiss]);
  return (
    <div className="toast" role="status">
      <span>{message}</span>
      <button type="button" className="btn btn-ghost" disabled={busy} onClick={onAction}>
        {actionLabel}
      </button>
    </div>
  );
}
