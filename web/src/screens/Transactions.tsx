import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useCategoryColour } from '../categoryColour';
import { catVars } from '../palette';
import { ApiError, clearTransactionCategory, getMeta, getTransactions, type Meta, type TxGroup, type TxRow } from '../api';
import { CategorySelect } from '../components/CategorySelect';
import { DataTable, type Column } from '../components/DataTable';
import { ChevronRight, PencilIcon } from '../components/Icons';
import { Toast } from '../components/Toast';
import { MonthSelect } from '../components/MonthSelect';
import { SearchBox } from '../components/SearchBox';
import { money, type View } from '../format';
import { QueryState } from '../QueryState';
import { clearWriteToken, getWriteToken } from '../writeToken';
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
        {r.editable && open ? (
          <button
            type="button"
            className="btn btn-ghost btn-icon tx-edit-btn"
            aria-label="Edit category"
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
  const [saved, setSaved] = useState<{ id: string; n: number } | null>(null);
  const [undoFailed, setUndoFailed] = useState(false);
  const [undoing, setUndoing] = useState(false);
  const queryClient = useQueryClient();
  const dismiss = useCallback(() => setSaved(null), []);
  const undo = async () => {
    const token = getWriteToken();
    if (!saved || !token) return;
    setUndoing(true);
    setUndoFailed(false);
    try {
      await clearTransactionCategory(saved.id, token);
      void Promise.all(['transactions', 'cycle', 'months', 'plan', 'accounts'].map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
      setSaved(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        clearWriteToken();
        setSaved(null);
      } else setUndoFailed(true);
    } finally {
      setUndoing(false);
    }
  };
  const toggle = (r: TxRow) => {
    if (r.editable) setOpenKey((k) => (k === rowKey(r) ? null : rowKey(r)));
  };
  const tableProps = (rows: TxRow[]) => ({
    onRowClick: (i: number) => toggle(rows[i]),
    isRowClickable: (i: number) => rows[i].editable,
    detail: (i: number) =>
      openKey === rowKey(rows[i]) ? <TransactionEditor row={rows[i]} onClose={() => setOpenKey(null)} onSaved={(r) => { setUndoFailed(false); setSaved((s) => ({ id: r.transaction_id, n: (s?.n ?? 0) + 1 })); }} /> : null,
  });
  const [params, setParams] = useSearchParams();
  const view = parseView(params.get('currency'));
  const category = params.get('category') ?? undefined;
  const text = params.get('text') ?? '';
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta });
  const colourOf = useCategoryColour();
  const month =
    params.get('month') ?? (meta.data ? (meta.data.open_month ?? meta.data.months[0]) : undefined);
  const tx = useQuery({
    queryKey: ['transactions', month, category, text, view],
    queryFn: () => getTransactions({ month: month as string, category, text: text === '' ? undefined : text, currency: view }),
    enabled: month !== undefined,
  });

  function update(key: string, value: string | undefined) {
    const next = new URLSearchParams(params);
    if (value === undefined) next.delete(key);
    else next.set(key, value);
    setParams(next);
  }

  const metaFailed = meta.isError;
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
        isEmpty={(d) => d.groups.length === 0 && d.to_review.length === 0}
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
          </div>
        )}
      </QueryState>
      {saved ? <Toast key={saved.n} message={undoFailed ? 'Undo failed, try again' : 'Category saved'} actionLabel="Undo" busy={undoing} onAction={() => void undo()} onDismiss={dismiss} /> : null}
    </>
  );
}
