import { useQuery } from '@tanstack/react-query';
import { useState, type CSSProperties } from 'react';
import { useSearchParams } from 'react-router-dom';
import { getPlan, type PlanScreen as PlanData } from '../api';
import { useCategoryColour } from '../categoryColour';
import { type View } from '../format';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { planText } from './cyclePanels';

type Cell = { month: string; amount: string };

function parseView(raw: string | null): View {
  return raw === 'UAH' || raw === 'USD' ? raw : 'ALL';
}

function Cells({ months, cells, view }: { months: string[]; cells: Cell[]; view: View }) {
  return (
    <>
      {months.map((m) => {
        const c = cells.find((x) => x.month === m);
        return (
          <td key={m} className="num">
            {c ? planText(c.amount, view) : '—'}
          </td>
        );
      })}
    </>
  );
}

function CategoryRows({ cat, months, view }: { cat: PlanData['categories'][number]; months: string[]; view: View }) {
  const [open, setOpen] = useState(false);
  const colour = useCategoryColour()(cat.category);
  return (
    <>
      <tr>
        <td className="cat-stripe" style={{ '--cat': colour } as CSSProperties}>
          <button type="button" className="plan-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
            <span aria-hidden="true">{open ? '▾' : '▸'} </span>
            {cat.category}
          </button>
        </td>
        <Cells months={months} cells={cat.cells} view={view} />
      </tr>
      {open
        ? cat.subcategories.map((s, i) => (
            <tr key={s.subcategory ?? 'none-' + i} className="plan-sub">
              <td>
                <span className="cat-dot" aria-hidden="true" style={{ '--cat': colour } as CSSProperties} />
                {s.subcategory ?? 'No subcategory'}
              </td>
              <Cells months={months} cells={s.cells} view={view} />
            </tr>
          ))
        : null}
    </>
  );
}

function Grid({ data, view }: { data: PlanData; view: View }) {
  return (
    <section className="panel panel-cream card-rows" aria-labelledby="plan-ahead">
      <div className="panel-head">
        <h2 id="plan-ahead">Plan ahead</h2>
        <span className="count-pill">{data.categories.length}</span>
      </div>
      {data.rate ? (
        <p className="stat-note">
          USD lines are converted at the NBU rate of {data.rate.day}: {data.rate.rate} UAH. Amounts for months ahead are estimates.
        </p>
      ) : null}
      <div className="data-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Category</th>
              {data.months.map((m) => (
                <th key={m} className="num">
                  {m}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.categories.map((c) => (
              <CategoryRows key={c.category} cat={c} months={data.months} view={view} />
            ))}
            <tr className="plan-total">
              <td>Total</td>
              <Cells months={data.months} cells={data.total} view={view} />
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function PlanScreen() {
  const [params] = useSearchParams();
  const view = parseView(params.get('currency'));
  const query = useQuery({
    queryKey: ['plan', view],
    queryFn: () => getPlan(view),
  });
  return (
    <>
      <header className="headline page-head">
        <div>
          <h1>Plan</h1>
        </div>
        <CurrencyToggle />
      </header>
      <QueryState
        isPending={query.isPending}
        isError={query.isError}
        error={query.error}
        data={query.data}
        refetch={query.refetch}
        isEmpty={(d) => d.categories.length === 0}
      >
        {(d) => (
          <div className="cycle">
            <Grid data={d} view={view} />
          </div>
        )}
      </QueryState>
    </>
  );
}
