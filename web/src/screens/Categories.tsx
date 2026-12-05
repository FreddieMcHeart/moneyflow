import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { getCategories, getMeta, type CategoriesScreen as CategoriesData } from '../api';
import { MonthSelect } from '../components/MonthSelect';
import { money, type View } from '../format';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { noSpendingYet, planText } from './cyclePanels';

type Cat = CategoriesData['categories'][number];

function parseView(raw: string | null): View {
  return raw === 'USD' || raw === 'ALL' ? raw : 'UAH';
}

function subCount(n: number): string {
  return n + (n === 1 ? ' subcategory' : ' subcategories');
}

function CategoryRows({ cat, view }: { cat: Cat; view: View }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr>
        <td>
          <button type="button" className="plan-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
            <span aria-hidden="true">{open ? '▾' : '▸'} </span>
            {cat.category}
          </button>
          {noSpendingYet(cat) && <span className="cchip cchip-none">no spending yet</span>}
        </td>
        <td className="num">{subCount(cat.subcategory_count)}</td>
        <td className="num">{money(cat.spent, view)}</td>
        <td className="num">{planText(cat.plan, view)}</td>
        <td className="num">{cat.count}</td>
      </tr>
      {open
        ? cat.subcategories.map((s, i) => (
            <tr key={s.subcategory ?? 'none-' + i} className="plan-sub">
              <td>
                {s.subcategory ?? 'No subcategory'}
                {noSpendingYet(s) && <span className="cchip cchip-none">no spending yet</span>}
              </td>
              <td className="num"></td>
              <td className="num">{money(s.spent, view)}</td>
              <td className="num">{planText(s.plan, view)}</td>
              <td className="num">{s.count}</td>
            </tr>
          ))
        : null}
    </>
  );
}

export function CategoriesScreen() {
  const [params, setParams] = useSearchParams();
  const view = parseView(params.get('currency'));
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta });
  const month =
    params.get('month') ?? (meta.data ? (meta.data.open_month ?? meta.data.months[0]) : undefined);
  const query = useQuery({
    queryKey: ['categories', month, view],
    queryFn: () => getCategories({ month, currency: view }),
    enabled: month !== undefined,
  });

  function setMonth(m: string) {
    const next = new URLSearchParams(params);
    next.set('month', m);
    setParams(next);
  }

  const metaFailed = meta.isError;
  return (
    <>
      <header className="headline page-head">
        <div>
          <h1>Categories</h1>
          {query.data ? <p className="headline-sub">{query.data.month}</p> : null}
        </div>
        <CurrencyToggle />
      </header>
      {meta.data && month !== undefined ? (
        <div className="tx-toolbar">
          <MonthSelect months={meta.data.months} value={month} onChange={setMonth} />
        </div>
      ) : null}
      <QueryState
        isPending={metaFailed ? false : meta.isPending || (month !== undefined && query.isPending)}
        isError={metaFailed || query.isError}
        error={metaFailed ? meta.error : query.error}
        data={query.data}
        refetch={() => (metaFailed ? meta.refetch() : query.refetch())}
        isEmpty={(d) => d.categories.length === 0}
      >
        {(d) => (
          <div className="cycle">
            <section className="panel panel-cream card-rows" role="region" aria-labelledby="categories-list">
              <div className="panel-head">
                <h2 id="categories-list">Categories</h2>
                <span className="count-pill">{d.categories.length}</span>
              </div>
              <div className="data-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Category</th>
                      <th className="num">Subcategories</th>
                      <th className="num">Spent</th>
                      <th className="num">Plan</th>
                      <th className="num">Count</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.categories.map((c) => (
                      <CategoryRows key={c.category} cat={c} view={view} />
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        )}
      </QueryState>
    </>
  );
}
