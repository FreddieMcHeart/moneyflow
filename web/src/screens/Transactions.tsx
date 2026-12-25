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
import { money, type View } from '../format';
import { QueryState } from '../QueryState';
import { SalaryToast, type SalarySaved } from './SalaryMonth';
import { TransactionEditor } from './TransactionEditor';
import { CurrencyToggle } from '../shell/CurrencyToggle';

function parseView(raw: string | null): View {
  return raw === 'UAH' || raw === 'USD' ? raw : 'ALL';
}

const COLUMNS: Column[] = [
  { key: 'date', label: 'Date', className: 'col-date' },
  { key: 'description', label: 'Description' },
  { key: 'account', label: 'Account', className: 'col-account' },
  { key: 'amount', label: 'Amount', align: 'right' },
];

const REVIEW_COLUMNS: Column[] = [
  { key: 'date', label: 'Date', className: 'col-date' },
  { key: 'description', label: 'Description' },
  { key: 'account', label: 'Account', className: 'col-account' },
  { key: 'mcc', label: 'MCC', className: 'col-mcc' },
  { key: 'amount', label: 'Amount', align: 'right' },
];

const NOT_COUNTED_COLUMNS: Column[] = [
  { key: 'date', label: 'Date', className: 'col-date' },
  { key: 'description', label: 'Description' },
  { key: 'account', label: 'Account', className: 'col-account' },
  { key: 'reason', label: 'Reason', className: 'col-reason' },
  { key: 'amount', label: 'Amount', align: 'right' },
  { key: 'undo', label: '', className: 'col-undo' },
];

// What the toast can take back.
type Undoable = { id: string; kind: 'category' | 'not-counted' };

function notCountedRows(rows: NotCountedRow[], busy: boolean, undo: (t: Undoable) => void) {
  return rows.map((r) => ({
    date: r.date,
    description: <span className="tx-desc">{r.description}</span>,
    account: r.account,
    reason: r.note,
    amount: money(r.amount, r.currency === 'USD' ? 'USD' : 'UAH'),
    undo: (
      <button type="button" className="btn btn-text" disabled={busy} onClick={() => undo({ id: r.transaction_id, kind: 'not-counted' })}>
        Undo
      </button>
    ),
  }));
}

const rowKey = (r: TxRow) => r.transaction_id + ':' + r.part;

function toRows(rows: TxRow[], view: View, open?: (r: TxRow) => void) {
  return rows.map((r) => ({
    date: r.date,
    description: (
      <>
        <span className="tx-desc">{r.description}</span>
        {r.ruled ? <span className="chip tx-edited">Edited</span> : null}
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
            aria-label={r.editable ? 'Edit category' : 'Edit month'}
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

const countText = (n: number) => n + (n === 1 ? ' transaction' : ' transactions');

function groupName(g: TxGroup): string {
  const cat = g.category ?? 'Uncategorised';
  return g.subcategory === null ? cat : cat + ', ' + g.subcategory;
}

function GroupTitle({ g }: { g: TxGroup }) {
  const cat = g.category ?? 'Uncategorised';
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
  const show = (t: Undoable, failure: string | null) => {
    setMonthSaved(null);
    setSaved((s) => ({ id: t.id, kind: t.kind, failure, n: failure !== null && s?.id === t.id && s.kind === t.kind ? s.n : (s?.n ?? 0) + 1 }));
  };
  const undo = async (t: Undoable) => {
    setUndoing(true);
    setSaved((s) => (s?.id === t.id ? { ...s, failure: null } : s));
    try {
      await (t.kind === 'category' ? clearTransactionCategory : clearNotCounted)(t.id);
      setSaved((s) => (s?.id === t.id ? null : s));
      // awaited: Undo stays off until the undone row has left the list
      await Promise.all(['transactions', 'cycle', 'months', 'plan', 'accounts'].map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
    } catch (e) {
      show(t, refusedText(e, 'Undo failed, try again'));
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
          <h1>Transactions</h1>
          {tx.data ? (
            <p className="headline-sub">
              {tx.data.month} · {countText(tx.data.groups.reduce((n, g) => n + g.count, 0) + tx.data.to_review.length)}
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
                  <h2 id="tx-review">To review</h2>
                  <span className="chip chip-count">{d.to_review.length}</span>
                </div>
                <DataTable columns={REVIEW_COLUMNS} rows={toRows(d.to_review, view, toggle)} label="To review table" {...tableProps(d.to_review)} />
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
                <DataTable columns={COLUMNS} rows={toRows(g.rows, view, toggle)} label={groupName(g) + ' table'} {...tableProps(g.rows)} />
              </section>
            ))}
            {d.not_counted.length > 0 ? (
              <section className="panel panel-plain card-rows" aria-labelledby="tx-group-not-counted">
                <div className="panel-head">
                  <h2 id="tx-group-not-counted">Not counted</h2>
                  <span className="chip chip-count">{d.not_counted.length}</span>
                </div>
                <DataTable columns={NOT_COUNTED_COLUMNS} rows={notCountedRows(d.not_counted, undoing, (t) => void undo(t))} label="Not counted table" />
              </section>
            ) : null}
          </div>
        )}
      </QueryState>
      {saved ? <Toast key={saved.n} message={saved.failure !== null ? saved.failure : saved.kind === 'category' ? 'Category saved' : 'Not counted'} actionLabel="Undo" busy={undoing} onAction={() => void undo(saved)} onDismiss={dismiss} /> : null}
      {monthSaved ? <SalaryToast key={monthSaved.n} saved={monthSaved} onDismiss={dismissMonth} /> : null}
    </>
  );
}
