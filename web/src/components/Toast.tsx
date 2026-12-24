import { useEffect, useLayoutEffect, useRef, type MouseEvent } from 'react';

// The kit toast: a status line with one action. It dismisses itself after a few seconds, counted again when the message changes.
export function Toast({ message, actionLabel, onAction, onDismiss, busy = false }: { message: string; actionLabel: string; onAction: (e: MouseEvent<HTMLButtonElement>) => void; onDismiss: () => void; busy?: boolean }) {
  useEffect(() => {
    const t = setTimeout(onDismiss, 8000);
    return () => clearTimeout(t);
  }, [onDismiss, message]);
  // the phone tab bar's height depends on how its labels wrap, so it is measured; app.css puts the toast above it
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const height = document.querySelector<HTMLElement>('.tabbar')?.offsetHeight;
    if (height) box.current?.style.setProperty('--tabbar-h', height + 'px');
  }, []);
  return (
    <div ref={box} className="toast" role="status">
      <span className="toast-dot" aria-hidden="true" />
      <span>{message}</span>
      <button type="button" className="btn btn-ghost" disabled={busy} onClick={onAction}>
        {actionLabel}
      </button>
    </div>
  );
}
