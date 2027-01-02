import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useCategoryColour } from '../categoryColour';
import { catVars } from '../palette';
import { clearNotCounted, clearTransactionCategory, getMeta, getTransactions, refusedText, type Meta, type NotCountedRow, type TxGroup, type TxRow, loadFailed } from '../api';
import { CategorySelect } from '../components/CategorySelect';
import { DataTable, type Column } from '../components/DataTable';
import { ChevronRight, PencilIcon } from '../components/Icons';
import { Toast } from '../components/Toast';
import { MonthSelect } from '../components/MonthSelect';
import { SearchBox } from '../components/SearchBox';
import { amountIn, money, parseView, type View } from '../format';
import { QueryState } from '../QueryState';
import { SalaryToast, type SalarySaved } from './SalaryMonth';
import { TransactionEditor } from './TransactionEditor';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { makeStale } from '../makeStale';
import { useTexts, type Texts } from '../i18n';

const columns = (t: Texts): Column[] => [
  { key: 'date', label: t.transactions.date, className: 'col-date' },
  { key: 'description', label: t.transactions.description },
  { key: 'account', label: t.transactions.account, className: 'col-account' },
  { key: 'amount', label: t.transactions.amount, align: 'right' },
];

const reviewColumns = (t: Texts): Column[] => [
  { key: 'date', label: t.transactions.date, className: 'col-date' },
  { key: 'description', label: t.transactions.description },
  { key: 'account', label: t.transactions.account, className: 'col-account' },
  { key: 'mcc', label: t.transactions.mcc, className: 'col-mcc' },
  { key: 'amount', label: t.transactions.amount, align: 'right' },
];

const notCountedColumns = (t: Texts): Column[] => [
  { key: 'date', label: t.transactions.date, className: 'col-date' },
  { key: 'description', label: t.transactions.description },
  { key: 'account', label: t.transactions.account, className: 'col-account' },
  { key: 'reason', label: t.txFields.reason, className: 'col-reason' },
  { key: 'amount', label: t.transactions.amount, align: 'right' },
  { key: 'undo', label: '', className: 'col-undo' },
];

// What the toast can take back.
type Undoable = { id: string; kind: 'category' | 'not-counted' };

function notCountedRows(t: Texts, rows: NotCountedRow[], busy: boolean, undo: (u: Undoable) => void) {
  return rows.map((r) => ({
    date: r.date,
    description: <span className="tx-desc">{r.description}</span>,
    account: r.account,
    reason: r.note,
    amount: amountIn(r.amount, r.currency),
    undo: (
      <button type="button" className="btn btn-text" disabled={busy} onClick={() => undo({ id: r.transaction_id, kind: 'not-counted' })}>
        {t.transactions.undo}
      </button>
    ),
  }));
}

const rowKey = (r: TxRow) => r.transaction_id + ':' + r.part;

function toRows(t: Texts, rows: TxRow[], view: View, open?: (r: TxRow) => void) {
  return rows.map((r) => ({
    date: r.date,
    description: (
      <>
        <span className="tx-desc">{r.description}</span>
        {r.ruled ? <span className="chip tx-edited">{t.transactions.edited}</span> : null}
      </>
    ),
    account: r.account,
    mcc: r.mcc ? <span className="chip chip-mcc">{r.mcc}</span> : <span className="tx-no-mcc">—</span>,
    amount: (
      <>
        {(r.editable || r.salary) && open ? (
          <button
            type="button"
            className="btn btn-ghost btn-icon tx-edit-btn"
            aria-label={r.editable ? t.transactions.editCategory : t.transactions.editMonth}
            onClick={(e) => {
              e.stopPropagation();
              open(r);
            }}
          >
            <PencilIcon />
          </button>
        ) : null}
        {money(view === 'ALL' ? (r.amount_uah ?? r.amount) : r.amount, view)}
      </>
    ),
  }));
}

function GroupTitle({ g }: { g: TxGroup }) {
  const t = useTexts();
  const cat = g.category ?? t.transactions.uncategorised;
  if (g.subcategory === null) return <>{cat}</>;
  return (
    <>
      {cat} <ChevronRight /> {g.subcategory}
    </>
  );
}

function Filters(props: {
  meta: Meta;
  month: string;
  category: string | undefined;
  text: string;
  update: (key: string, value: string | undefined) => void;
}) {
  const { meta, month, category, text, update } = props;
  return (
    <div className="tx-toolbar">
      <MonthSelect months={meta.months} value={month} onChange={(m) => update('month', m)} />
      <CategorySelect categories={meta.categories} value={category} onChange={(c) => update('category', c)} />
      <SearchBox key={text} value={text} onSubmit={(t) => update('text', t === '' ? undefined : t)} />
    </div>
  );
}

export function TransactionsScreen() {
  const t = useTexts();
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [saved, setSaved] = useState<(Undoable & { n: number; failure: string | null }) | null>(null);
  const [undoing, setUndoing] = useState(false);
  // one toast at a time: a month answer and a category take each other's place
  const [monthSaved, setMonthSaved] = useState<(SalarySaved & { n: number }) | null>(null);
  const dismissMonth = useCallback(() => setMonthSaved(null), []);
  const showMonth = (s: SalarySaved) => {
    setSaved(null);
    setMonthSaved((old) => ({ ...s, n: (old?.n ?? 0) + 1 }));
  };
  const queryClient = useQueryClient();
  const dismiss = useCallback(() => setSaved(null), []);
  // A new transaction or kind remounts the toast, which restarts its timer.
  const show = (u: Undoable, failure: string | null) => {
    setMonthSaved(null);
    setSaved((s) => ({ id: u.id, kind: u.kind, failure, n: failure !== null && s?.id === u.id && s.kind === u.kind ? s.n : (s?.n ?? 0) + 1 }));
  };
  const undo = async (u: Undoable) => {
    setUndoing(true);
    setSaved((s) => (s?.id === u.id ? { ...s, failure: null } : s));
    try {
      await (u.kind === 'category' ? clearTransactionCategory : clearNotCounted)(u.id);
      setSaved((s) => (s?.id === u.id ? null : s));
      // awaited: Undo stays off until the undone row has left the list
      await makeStale(queryClient);
    } catch (e) {
      show(u, refusedText(e, t.transactions.undoFailed));
    } finally {
      setUndoing(false);
    }
  };
  const toggle = (r: TxRow) => {
    if (r.editable || r.salary) setOpenKey((k) => (k === rowKey(r) ? null : rowKey(r)));
  };
  const tableProps = (rows: TxRow[]) => ({
    onRowClick: (i: number) => toggle(rows[i]),
    isRowClickable: (i: number) => rows[i].editable || rows[i].salary,
    detail: (i: number) =>
      openKey === rowKey(rows[i]) ? <TransactionEditor row={rows[i]} onClose={() => setOpenKey(null)} onSaved={(r, kind) => show({ id: r.transaction_id, kind }, null)} onMonthSaved={showMonth} /> : null,
  });
  const [params, setParams] = useSearchParams();
  const view = parseView(params.get('currency'));
  const category = params.get('category') ?? undefined;
  const text = params.get('text') ?? '';
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta });
  const colourOf = useCategoryColour();
  // A month can go away with the salary that opened it: the open month takes its place.
  const asked = params.get('month');
  const month =
    asked !== null && (!meta.data || meta.data.months.includes(asked)) ? asked : (meta.data?.open_month ?? meta.data?.months[0]);
  const tx = useQuery({
    queryKey: ['transactions', month, category, text, view],
    queryFn: () => getTransactions({ month: month as string, category, text: text === '' ? undefined : text, currency: view }),
    enabled: month !== undefined,
  });

  // A row that left the list closes its editor for good: it must not open by itself when the row is back.
  // Not while a fetch runs: the rows on screen are still the old ones.
  const listed = tx.data && !tx.isFetching ? [...tx.data.to_review, ...tx.data.groups.flatMap((g) => g.rows)] : null;
  if (openKey !== null && listed && !listed.some((r) => rowKey(r) === openKey)) setOpenKey(null);

  function update(key: string, value: string | undefined) {
    const next = new URLSearchParams(params);
    if (value === undefined) next.delete(key);
    else next.set(key, value);
    setParams(next);
  }

  const metaFailed = loadFailed(meta);
  return (
    <>
      <header className="headline page-head">
        <div>
          <h1>{t.nav.transactions}</h1>
          {tx.data ? (
            <p className="headline-sub">
              {t.transactions.headline(tx.data.month, tx.data.groups.reduce((n, g) => n + g.count, 0) + tx.data.to_review.length)}
            </p>
          ) : null}
        </div>
        <CurrencyToggle />
      </header>
      {meta.data && month !== undefined ? (
        <Filters meta={meta.data} month={month} category={category} text={text} update={update} />
      ) : null}
      <QueryState
        isPending={metaFailed ? false : meta.isPending || (month !== undefined && tx.isPending)}
        isError={metaFailed || tx.isError}
        error={metaFailed ? meta.error : tx.error}
        data={tx.data}
        refetch={() => (metaFailed ? meta.refetch() : tx.refetch())}
        isEmpty={(d) => d.groups.length === 0 && d.to_review.length === 0 && d.not_counted.length === 0}
      >
        {(d) => (
          <div className="cycle">
            {d.to_review.length > 0 ? (
              <section className="panel panel-review card-rows" aria-labelledby="tx-review">
                <div className="panel-head">
                  <h2 id="tx-review">{t.transactions.toReview}</h2>
                  <span className="chip chip-count">{d.to_review.length}</span>
                </div>
                <DataTable columns={reviewColumns(t)} rows={toRows(t, d.to_review, view, toggle)} label={t.transactions.toReviewTable} {...tableProps(d.to_review)} />
              </section>
            ) : null}
            {d.groups.map((g, i) => (
              <section key={i} className="panel panel-plain card-rows" aria-labelledby={'tx-group-' + i}>
                <div className="panel-head">
                  <h2 id={'tx-group-' + i}>
                    <span className="cat-dot" aria-hidden="true" style={g.category === null ? catVars(undefined) : colourOf(g.category)} />
                    <GroupTitle g={g} />
                  </h2>
                  <span className="chip chip-count">{g.count}</span>
                  <span className="num panel-head-end">{money(g.total, view)}</span>
                </div>
                <DataTable columns={columns(t)} rows={toRows(t, g.rows, view, toggle)} label={t.transactions.groupTable(g.category, g.subcategory)} {...tableProps(g.rows)} />
              </section>
            ))}
            {d.not_counted.length > 0 ? (
              <section className="panel panel-plain card-rows" aria-labelledby="tx-group-not-counted">
                <div className="panel-head">
                  <h2 id="tx-group-not-counted">{t.transactions.notCounted}</h2>
                  <span className="chip chip-count">{d.not_counted.length}</span>
                </div>
                <DataTable columns={notCountedColumns(t)} rows={notCountedRows(t, d.not_counted, undoing, (u) => void undo(u))} label={t.transactions.notCountedTable} />
              </section>
            ) : null}
          </div>
        )}
      </QueryState>
      {saved ? <Toast key={saved.n} message={saved.failure !== null ? saved.failure : saved.kind === 'category' ? t.transactions.categorySaved : t.transactions.notCounted} actionLabel={t.transactions.undo} busy={undoing} onAction={() => void undo(saved)} onDismiss={dismiss} /> : null}
      {monthSaved ? <SalaryToast key={monthSaved.n} saved={monthSaved} onDismiss={dismissMonth} /> : null}
    </>
  );
}
