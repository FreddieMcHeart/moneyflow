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
import { ArrowRight, ChevronRight } from "../components/Icons";
import { Modal } from "../components/Modal";
import { CategoryFields, ReasonField } from "../components/TxFields";
import { amountIn, dayMonth } from "../format";
import { SalaryMonthForm, type SalarySaved } from "./SalaryMonth";
import { monthYear } from "./salaryText";
import { makeStale } from '../makeStale';
import { texts, useTexts } from '../i18n';

const NONE = "";

type Snapshot = RulingChange["new"];

const isMark = (s: Snapshot): s is NotCountedSnapshot => s !== null && "not_counted" in s;

function snap(s: Snapshot): ReactNode {
  if (s === null) return "—";
  if (isMark(s)) return texts().transactions.notCounted;
  if ("budget_month" in s) return texts().transactions.budgetMonthFrom(s.budget_month, s.start);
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
  s === null && other !== null && "budget_month" in other ? texts().transactions.noMonth : snap(s);

function stamp(iso: string): string {
  return iso.slice(0, 10) + " " + iso.slice(11, 16);
}

function History({ id }: { id: string }) {
  const t = useTexts();
  const q = useQuery({
    queryKey: ["transaction-history", id],
    queryFn: () => getTransactionHistory(id),
  });
  return (
    <div className="tx-history">
      <h3 className="tx-history-title">{t.transactions.history}</h3>
      {q.data && q.data.length === 0 ? (
        <p className="plan-editor-note">
          {t.transactions.noChanges}
        </p>
      ) : null}
      {q.data?.map((c) => (
        <p key={c.seq} className="tx-history-line">
          <span>{stamp(c.created_at) + (c.who ? " · " + c.who : "")}</span>{" "}
          <span>{side(c.old, c.new)}</span>{" "}
          <ArrowRight />{" "}
          <span>
            {isMark(c.new) ? t.transactions.notCountedNote(c.new.note) : c.new === null && isMark(c.old) ? t.transactions.countedAgain : side(c.new, c.old)}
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
  const t = useTexts();
  const titleId = useId();
  const queryClient = useQueryClient();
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
      void makeStale(queryClient);
    } catch (e) {
      setError(e instanceof Error ? e.message : t.transactions.saveFailed);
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
      {t.common.cancel}
    </button>
  );

  const monthLine = row.salary && salary?.month && salary.start ? (
    <div className="salary-line">
      <div>
        <p>{t.transactions.salaryFor(monthYear(salary.month))}</p>
        <p className="plan-editor-note">
          {t.transactions.countsFrom(dayMonth(salary.start), salary.start === salary.date)}
        </p>
      </div>
      {/* autoFocus: back from the month form, so focus stays in the dialog */}
      <button type="button" className="btn btn-text" autoFocus={chose} disabled={pending} onClick={() => setChoosing(true)}>
        {t.transactions.changeMonth}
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
    <h2 id={titleId} className="modal-title">{marking ? t.transactions.dontCountTitle : row.salary ? row.description : t.transactions.changeCategory}</h2>
    {marking ? (
      <form
        className="tx-mark"
        onSubmit={(e) => {
          e.preventDefault();
          if (note !== "") void mark();
        }}
      >
        <p className="plan-editor-note">
          {row.description} · {amountIn(row.amount, row.currency)} · {row.date}
        </p>
        <ReasonField value={reason} onChange={setReason} />
        <p className="plan-editor-note">{t.transactions.leavesTotals}</p>
        {errorLine}
        <div className="modal-actions">
          {cancel}
          <button type="submit" className="btn btn-primary" disabled={note === "" || pending}>
            {t.common.save}
          </button>
        </div>
      </form>
    ) : (
    <>
      {monthLine}
      {row.editable ? (
      <CategoryFields
        entries={entries}
        category={category}
        sub={sub}
        onCategory={(v) => {
          setCategory(v);
          setSub(NONE);
        }}
        onSub={setSub}
      />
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
        {t.transactions.dontCount}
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
        {t.common.save}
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
