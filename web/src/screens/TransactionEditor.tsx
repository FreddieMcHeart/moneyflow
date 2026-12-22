import { createPortal } from "react-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import {
  ApiError,
  getCategories,
  getTransactionHistory,
  putTransactionCategory,
  type RulingSnapshot,
  type TxRow,
} from "../api";
import { useCategoryColour } from "../categoryColour";
import { ArrowRight, ChevronRight } from "../components/Icons";
import { Select } from "../components/Select";
import { useWriteTokenState } from "./Plan";

const NONE = "";
const FOCUSABLE = 'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"]):not([role="dialog"])';
const INVALIDATE = ["transactions", "cycle", "months", "plan", "accounts"];

function snap(s: RulingSnapshot | null): ReactNode {
  if (s === null) return "—";
  return s.subcategory === null ? (
    s.category
  ) : (
    <>
      {s.category} <ChevronRight /> {s.subcategory}
    </>
  );
}

function stamp(iso: string): string {
  return iso.slice(0, 10) + " " + iso.slice(11, 16);
}

function History({ id }: { id: string }) {
  const q = useQuery({
    queryKey: ["transaction-history", id],
    queryFn: () => getTransactionHistory(id),
  });
  return (
    <div className="tx-history">
      <h3 className="tx-history-title">Change history</h3>
      {q.data && q.data.length === 0 ? (
        <p className="plan-editor-note">
          No changes yet. The category comes from the rules.
        </p>
      ) : null}
      {q.data?.map((c) => (
        <p key={c.seq} className="tx-history-line">
          <span>{stamp(c.created_at)}</span>{" "}
          <span>{snap(c.old)}</span>{" "}
          <ArrowRight />{" "}
          <span>{snap(c.new)}</span>
        </p>
      ))}
    </div>
  );
}

export function TransactionEditor({
  row,
  onClose,
  onSaved,
}: {
  row: TxRow;
  onClose: () => void;
  onSaved?: (row: TxRow) => void;
}) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(typeof document === "undefined" ? null : document.activeElement);
  const queryClient = useQueryClient();
  const colourOf = useCategoryColour();
  const tokenState = useWriteTokenState();
  const cats = useQuery({ queryKey: ["categories"], queryFn: getCategories });
  const [category, setCategory] = useState(row.category ?? "");
  const [sub, setSub] = useState(row.subcategory ?? NONE);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Escape closes the editor wherever focus is (row, pencil, a field). A closed Select ignores Escape; an open one
  // handles it and prevents default, so only the first closes the editor.
  const live = useRef({ pending, onClose });
  useEffect(() => {
    live.current = { pending, onClose };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented && !live.current.pending) live.current.onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  // Focus moves into the dialog on open and returns to the opener on close.
  useEffect(() => {
    const from = opener.current;
    const first = dialogRef.current?.querySelector<HTMLElement>(FOCUSABLE);
    (first ?? dialogRef.current)?.focus();
    return () => {
      if (from instanceof HTMLElement && from.isConnected) from.focus();
    };
  }, []);
  // Tab wraps inside the dialog.
  function trap(e: ReactKeyboardEvent<HTMLDivElement>) {
    if (e.key !== "Tab") return;
    const items = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    const at = document.activeElement;
    if (e.shiftKey && (at === first || at === dialogRef.current)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && at === last) {
      e.preventDefault();
      first.focus();
    }
  }

  const entries = cats.data?.categories ?? [];
  const subs = (
    entries.find((c) => c.category === category)?.subcategories ?? []
  ).filter((s): s is string => !!s);
  const changed =
    category !== (row.category ?? "") || sub !== (row.subcategory ?? NONE);

  async function run(write: (token: string) => Promise<unknown>, done?: () => void) {
    if (!tokenState.token || pending) return;
    setPending(true);
    setError(null);
    try {
      await write(tokenState.token);
      onClose();
      done?.();
      void Promise.all(
        INVALIDATE.map((k) => queryClient.invalidateQueries({ queryKey: [k] })),
      );
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) tokenState.drop();
      else setError(e instanceof Error ? e.message : "Save failed");
      setPending(false);
    }
  }

  const save = () =>
    run((token) =>
      putTransactionCategory(
        row.transaction_id,
        { category, subcategory: sub === NONE ? null : sub },
        token,
      ),
      () => onSaved?.(row),
    );

  // In document.body: inside the table wrap (isolated on a phone) the table paints over the dialog.
  return createPortal(
    <div className="modal-backdrop" onClick={(e) => { e.stopPropagation(); if (!pending) onClose(); }}>
    <div ref={dialogRef} className="modal plan-editor tx-editor" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={0} onKeyDown={trap} onClick={(e) => e.stopPropagation()}>
    <h2 id={titleId} className="modal-title">Change category</h2>
      <div className="field-box">
      <span className="field-label" aria-hidden="true">Category</span>
      <Select
        label="Category"
        value={category}
        placeholder="Choose…"
        options={entries.map((c) => ({ value: c.category, label: c.category, colourStyle: colourOf(c.category) }))}
        onChange={(v) => {
          setCategory(v);
          setSub(NONE);
        }}
      />
      </div>
      <div className="field-box">
      <span className="field-label" aria-hidden="true">Subcategory</span>
      <Select
        label="Subcategory"
        value={sub}
        options={[{ value: NONE, label: 'none' }, ...subs.map((s) => ({ value: s, label: s }))]}
        onChange={setSub}
      />
      </div>
      {!tokenState.token ? (
        <div className="plan-editor-token">
          <input
            type="password"
            className="field"
            placeholder="Write token"
            aria-label="Write token"
            value={tokenState.tokenDraft}
            onChange={(e) => tokenState.setTokenDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter") return;
              e.preventDefault();
              tokenState.keep();
            }}
          />
          <button type="button" className="btn btn-secondary" onClick={tokenState.keep}>
            Keep token
          </button>
          <span className="plan-editor-note">
            Enter the write token to save changes.
          </span>
        </div>
      ) : null}
      {error ? (
        <span className="plan-editor-note plan-editor-error">{error}</span>
      ) : null}
      <History id={row.transaction_id} />
    <div className="modal-actions">
      <button type="button" className="btn btn-ghost" disabled={pending} onClick={onClose}>
        Cancel
      </button>
      <button
        type="button"
        className="btn btn-primary"
        disabled={!changed || category === "" || pending}
        onClick={() => void save()}
      >
        Save
      </button>
    </div>
    </div>
    </div>,
    document.body,
  );
}
