import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type ReactNode } from "react";
import {
  getCategories,
  getSalary,
  getTransactionHistory,
  putNotCounted,
  putTransactionCategory,
  type NotCountedSnapshot,
  type RulingChange,
  type TxRow,
} from "../api";
import { useCategoryColour } from "../categoryColour";
import { ArrowRight, ChevronRight } from "../components/Icons";
import { Modal } from "../components/Modal";
import { Select } from "../components/Select";
import { dayMonth, money } from "../format";
import { SalaryMonthForm, type SalarySaved } from "./SalaryMonth";
import { monthYear } from "./salaryText";

const NONE = "";
const INVALIDATE = ["transactions", "cycle", "months", "plan", "accounts"];

type Snapshot = RulingChange["new"];

const isMark = (s: Snapshot): s is NotCountedSnapshot => s !== null && "not_counted" in s;

function snap(s: Snapshot): ReactNode {
  if (s === null) return "—";
  if (isMark(s)) return "Not counted";
  if ("budget_month" in s) return s.budget_month + ", from " + s.start;
  if (s.category === null) return "—";
  return s.subcategory === null ? (
    s.category
  ) : (
    <>
      {s.category} <ChevronRight /> {s.subcategory}
    </>
  );
}

// next to a month answer, no answer reads as "No month"
const side = (s: Snapshot, other: Snapshot): ReactNode =>
  s === null && other !== null && "budget_month" in other ? "No month" : snap(s);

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
          <span>{side(c.old, c.new)}</span>{" "}
          <ArrowRight />{" "}
          <span>
            {isMark(c.new) ? "Not counted: " + c.new.note : c.new === null && isMark(c.old) ? "Counted again" : side(c.new, c.old)}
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
  onMonthSaved,
}: {
  row: TxRow;
  onClose: () => void;
  onSaved?: (row: TxRow, kind: "category" | "not-counted") => void;
  onMonthSaved?: (saved: SalarySaved) => void;
}) {
  const titleId = useId();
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
  // A salary row shows its month, and the same dialog shows the form that changes it.
  const salary = useQuery({ queryKey: ["salary", row.transaction_id], queryFn: () => getSalary(row.transaction_id), enabled: row.salary, retry: false }).data;
  const [choosing, setChoosing] = useState(false);
  const [chose, setChose] = useState(false);
  const [monthPending, setMonthPending] = useState(false);
  const closeMonth = () => {
    setChoosing(false);
    setChose(true);
  };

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

  const monthLine = row.salary && salary?.month && salary.start ? (
    <div className="salary-line">
      <div>
        <p>Salary for {monthYear(salary.month)}</p>
        <p className="plan-editor-note">
          Counts from {dayMonth(salary.start)}{salary.start === salary.date ? ", the day it came" : ""}
        </p>
      </div>
      {/* autoFocus: back from the month form, so focus stays in the dialog */}
      <button type="button" className="btn btn-text" autoFocus={chose} disabled={pending} onClick={() => setChoosing(true)}>
        Change month
      </button>
    </div>
  ) : null;

  return (
    <Modal
      className={choosing ? "modal plan-editor salary-dialog" : "modal plan-editor tx-editor"}
      labelledBy={titleId}
      busy={pending || monthPending}
      onClose={choosing ? closeMonth : onClose}
    >
    {choosing ? (
      <SalaryMonthForm
        id={row.transaction_id}
        canRemove
        titleId={titleId}
        onPending={setMonthPending}
        onClose={closeMonth}
        onSaved={(saved) => {
          closeMonth();
          onMonthSaved?.(saved);
        }}
      />
    ) : (
    <>
    <h2 id={titleId} className="modal-title">{marking ? "Don't count this transaction" : row.salary ? row.description : "Change category"}</h2>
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
      {monthLine}
      {row.editable ? (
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
      </>
      ) : null}
      {errorLine}
      <History id={row.transaction_id} />
    <div className="modal-actions">
      {row.editable ? (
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
      ) : null}
      {cancel}
      {row.editable ? (
      <button
        type="button"
        className="btn btn-primary"
        disabled={!changed || category === "" || pending}
        onClick={() => void save()}
      >
        Save
      </button>
      ) : null}
    </div>
    </>
    )}
    </>
    )}
    </Modal>
  );
}
