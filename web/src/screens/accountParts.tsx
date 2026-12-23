import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { ApiError } from '../api';

const TRANSFER_KEYS = ['accounts', 'transfers', 'cycle', 'months', 'transactions'];

export const errorText = (e: unknown): string => (e instanceof ApiError ? e.detail : e instanceof Error ? e.message : String(e));

export function useRefresh(keys: string[] = TRANSFER_KEYS) {
  const queryClient = useQueryClient();
  return () => Promise.all(keys.map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
}

export function SectionHead({ id, title, count, sum }: { id: string; title: string; count?: number; sum: string }) {
  return (
    <div className="panel-head">
      <h2 id={id}>{title}</h2>
      {count === undefined ? null : <span className="chip chip-count">{count}</span>}
      <span className="num panel-head-end acct-sum">{sum}</span>
    </div>
  );
}

export function Segmented<T extends string>({ label, name, value, options, disabled = false, onChange }: { label: string; name: string; value: T | null; options: [T, string][]; disabled?: boolean; onChange: (value: T) => void }) {
  return (
    <div className="acct-seg" role="radiogroup" aria-label={label}>
      {options.map(([v, text]) => (
        <label key={v}>
          <input type="radio" name={name} checked={value === v} disabled={disabled} onChange={() => onChange(v)} />
          <span>{text}</span>
        </label>
      ))}
    </div>
  );
}

export function UndoDialog({ title, children, undo, refresh, onClose }: { title: string; children: ReactNode; undo: () => Promise<void>; refresh: () => Promise<unknown>; onClose: () => void }) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: undo,
    onSuccess: async () => {
      onClose();
      await refresh();
    },
    onError: (e) => setError(errorText(e)),
  });
  useEffect(() => {
    dialogRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div ref={dialogRef} className="modal" role="dialog" aria-modal="true" aria-labelledby="acct-undo-title" tabIndex={-1} onClick={(e) => e.stopPropagation()}>
        <h2 id="acct-undo-title" className="modal-title">
          {title}
        </h2>
        <p className="stat-note">{children}</p>
        {error ? (
          <p role="alert" className="acct-error">
            {error}
          </p>
        ) : null}
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" disabled={mutation.isPending} onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn btn-primary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
            Undo
          </button>
        </div>
      </div>
    </div>
  );
}
