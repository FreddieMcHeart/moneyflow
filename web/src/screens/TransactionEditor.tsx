import { createPortal } from "react-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import {
  getCategories,
  getTransactionHistory,
  putNotCounted,
  putTransactionCategory,
  type NotCountedSnapshot,
  type RulingChange,
  type TxRow,
} from "../api";
import { useCategoryColour } from "../categoryColour";
import { ArrowRight, ChevronRight } from "../components/Icons";
import { Select } from "../components/Select";
import { money } from "../format";

const NONE = "";
const FOCUSABLE = 'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"]):not([role="dialog"])';
const INVALIDATE = ["transactions", "cycle", "months", "plan", "accounts"];

type Snapshot = RulingChange["new"];

const isMark = (s: Snapshot): s is NotCountedSnapshot => s !== null && "not_counted" in s;

function snap(s: Snapshot): ReactNode {
  if (s === null) return "—";
  if (isMark(s)) return "Not counted";
  if ("budget_month" in s) return "—";
  if (s.category === null) return "—";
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
          <span>
            {isMark(c.new) ? "Not counted: " + c.new.note : c.new === null && isMark(c.old) ? "Counted again" : snap(c.new)}
          </span>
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
  onSaved?: (row: TxRow, kind: "category" | "not-counted") => void;
}) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(typeof document === "undefined" ? null : document.activeElement);
  const queryClient = useQueryClient();
  const colourOf = useCategoryColour();
  const cats = useQuery({ queryKey: ["categories"], queryFn: getCategories });
  const [category, setCategory] = useState(row.category ?? "");
  const [sub, setSub] = useState(row.subcategory ?? NONE);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The same dialog shows the category form or, after "Don't count", the reason form.
  const [marking, setMarking] = useState(false);
  const [reason, setReason] = useState("");
  const note = reason.trim();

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

  async function run(write: () => Promise<unknown>, done?: () => void) {
    if (pending) return;
    setPending(true);
    setError(null);
    try {
      await write();
      onClose();
      done?.();
      void Promise.all(
        INVALIDATE.map((k) => queryClient.invalidateQueries({ queryKey: [k] })),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
      setPending(false);
    }
  }

  const save = () =>
    run(() =>
      putTransactionCategory(
        row.transaction_id,
        { category, subcategory: sub === NONE ? null : sub },
      ),
      () => onSaved?.(row, "category"),
    );

  const mark = () =>
    run(
      () => putNotCounted(row.transaction_id, note),
      () => onSaved?.(row, "not-counted"),
    );

  const errorLine = error ? (
    <span className="plan-editor-note plan-editor-error" role="alert">{error}</span>
  ) : null;
  const cancel = (
    <button type="button" className="btn btn-ghost" disabled={pending} onClick={onClose}>
      Cancel
    </button>
  );

  // In document.body: inside the table wrap (isolated on a phone) the table paints over the dialog.
  return createPortal(
    <div className="modal-backdrop" onClick={(e) => { e.stopPropagation(); if (!pending) onClose(); }}>
    <div ref={dialogRef} className="modal plan-editor tx-editor" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={0} onKeyDown={trap} onClick={(e) => e.stopPropagation()}>
    <h2 id={titleId} className="modal-title">{marking ? "Don't count this transaction" : "Change category"}</h2>
    {marking ? (
      <form
        className="tx-mark"
        onSubmit={(e) => {
          e.preventDefault();
          if (note !== "") void mark();
        }}
      >
        <p className="plan-editor-note">
          {row.description} · {money(row.amount, row.currency === "USD" ? "USD" : "UAH")} · {row.date}
        </p>
        <label className="field-box">
          <span className="field-label">Reason</span>
          <input
            className="field"
            autoFocus
            maxLength={200}
            placeholder="For example: paid for a friend"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
        <p className="plan-editor-note">It leaves its group and every total. You can undo it.</p>
        {errorLine}
        <div className="modal-actions">
          {cancel}
          <button type="submit" className="btn btn-primary" disabled={note === "" || pending}>
            Save
          </button>
        </div>
      </form>
    ) : (
    <>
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
      {errorLine}
      <History id={row.transaction_id} />
    <div className="modal-actions">
      <button
        type="button"
        className="btn btn-text tx-skip"
        disabled={pending}
        onClick={() => {
          setError(null);
          setMarking(true);
        }}
      >
        Don't count
      </button>
      {cancel}
      <button
        type="button"
        className="btn btn-primary"
        disabled={!changed || category === "" || pending}
        onClick={() => void save()}
      >
        Save
      </button>
    </div>
    </>
    )}
    </div>
    </div>,
    document.body,
  );
}
