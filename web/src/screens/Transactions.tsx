import { useQuery } from '@tanstack/react-query';
import type { CSSProperties } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CAT_NONE, useCategoryColour } from '../categoryColour';
import { getMeta, getTransactions, type Meta, type TxGroup, type TxRow } from '../api';
import { CategorySelect } from '../components/CategorySelect';
import { DataTable, type Column } from '../components/DataTable';
import { MonthSelect } from '../components/MonthSelect';
import { SearchBox } from '../components/SearchBox';
import { money, type View } from '../format';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';

function parseView(raw: string | null): View {
  return raw === 'UAH' || raw === 'USD' ? raw : 'ALL';
}

const COLUMNS: Column[] = [
  { key: 'date', label: 'Date', className: 'col-date' },
  { key: 'description', label: 'Description' },
  { key: 'account', label: 'Account' },
  { key: 'amount', label: 'Amount', align: 'right' },
];

const REVIEW_COLUMNS: Column[] = [
  { key: 'date', label: 'Date', className: 'col-date' },
  { key: 'description', label: 'Description' },
  { key: 'account', label: 'Account' },
  { key: 'mcc', label: 'MCC', className: 'col-mcc' },
  { key: 'amount', label: 'Amount', align: 'right' },
];

function toRows(rows: TxRow[], view: View) {
  return rows.map((r) => ({
    date: r.date,
    description: r.description,
    account: r.account,
    mcc: r.mcc ? <span className="mcc-chip">{r.mcc}</span> : '—',
    amount: money(view === 'ALL' ? (r.amount_uah ?? r.amount) : r.amount, view),
  }));
}

function groupName(g: TxGroup): string {
  const cat = g.category ?? 'Uncategorised';
  return g.subcategory === null ? cat : cat + ' › ' + g.subcategory;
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
              {tx.data.month} · {tx.data.groups.reduce((n, g) => n + g.count, 0) + tx.data.to_review.length} transactions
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
                  <span className="count-pill">{d.to_review.length}</span>
                </div>
                <DataTable columns={REVIEW_COLUMNS} rows={toRows(d.to_review, view)} label="To review table" />
              </section>
            ) : null}
            {d.groups.map((g, i) => (
              <section key={i} className="panel panel-plain card-rows" aria-labelledby={'tx-group-' + i}>
                <div className="panel-head">
                  <h2 id={'tx-group-' + i}>
                    <span className="cat-dot" aria-hidden="true" style={{ '--cat': g.category === null ? CAT_NONE : colourOf(g.category) } as CSSProperties} />
                    {groupName(g)}
                  </h2>
                  <span className="count-pill">{g.count}</span>
                  <span className="num panel-head-end">{money(g.total, view)}</span>
                </div>
                <DataTable columns={COLUMNS} rows={toRows(g.rows, view)} label={groupName(g) + ' table'} />
              </section>
            ))}
          </div>
        )}
      </QueryState>
    </>
  );
}
