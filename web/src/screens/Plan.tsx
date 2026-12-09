import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError, getPlan, putPlanAmount, type PlanScreen as PlanData } from '../api';
import { useCategoryColour } from '../categoryColour';
import { type View } from '../format';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { clearWriteToken, getWriteToken, setWriteToken } from '../writeToken';
import { planText } from './cyclePanels';

type Cell = { month: string; amount: string; currency?: string | null; native?: string | null };
type Target = { category: string; subcategory: string | null; openMonth: string };

const NO_TOKEN = 'Enter the write token to save';

function EditableCell({ cell, target, view }: { cell: Cell & { currency: string }; target: Target; view: View }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [token, setToken] = useState<string | null>(null);
  const [tokenDraft, setTokenDraft] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);

  useEffect(() => {
    if (!editing && restoreFocus.current) {
      restoreFocus.current = false;
      buttonRef.current?.focus();
    }
  }, [editing]);

  const open = () => {
    setDraft(cell.native ?? '');
    setToken(getWriteToken());
    setError(null);
    setEditing(true);
  };
  const close = () => {
    restoreFocus.current = true;
    setEditing(false);
    setError(null);
  };
  const keepToken = () => {
    const t = tokenDraft.trim();
    if (!t) return;
    setWriteToken(t);
    setToken(t);
    setTokenDraft('');
  };
  const save = async () => {
    const current = getWriteToken();
    if (!current || pending) return;
    setPending(true);
    setError(null);
    try {
      await putPlanAmount(
        {
          month: cell.month,
          category: target.category,
          subcategory: target.subcategory ?? '',
          currency: cell.currency,
          amount: draft.trim().replace(',', '.'),
        },
        current,
      );
      restoreFocus.current = true;
      setEditing(false);
      void Promise.all(['plan', 'cycle', 'months'].map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        clearWriteToken();
        setToken(null);
      }
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      setPending(false);
    }
  };

  if (!editing) {
    return (
      <button
        type="button"
        className="plan-amount"
        ref={buttonRef}
        aria-label={`Edit ${target.subcategory ?? 'No subcategory'}, ${cell.month}`}
        onClick={open}
      >
        {planText(cell.amount, view)}
      </button>
    );
  }
  return (
    <div
      className="plan-editor"
      onKeyDown={(e) => {
        if (e.key === 'Escape') close();
      }}
    >
      <div className="plan-editor-row">
        <span className={error ? 'plan-editor-amount has-error' : 'plan-editor-amount'}>
        <input
          type="text"
          inputMode="decimal"
          aria-label={`Amount for ${target.subcategory ?? 'No subcategory'}, ${cell.month}`}
          value={draft}
          autoFocus
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              void save();
            }
          }}
        />
        <span className="plan-editor-cur">{cell.currency}</span>
        </span>
        <button type="button" className="btn btn-primary" disabled={!token || pending} onClick={() => void save()}>
          Save
        </button>
        <button type="button" className="btn" onClick={close}>
          Cancel
        </button>
      </div>
      {!token ? (
        <div className="plan-editor-row plan-editor-token">
          <input
            type="password"
            placeholder="Write token"
            aria-label="Write token"
            value={tokenDraft}
            onChange={(e) => setTokenDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                keepToken();
              }
            }}
          />
          <button type="button" className="btn" onClick={keepToken}>
            Keep token
          </button>
          <span className="plan-editor-note">{NO_TOKEN}</span>
        </div>
      ) : null}
      {error ? (
        <div className="plan-editor-note plan-editor-error" role="alert">
          {error}
        </div>
      ) : null}
    </div>
  );
}

function parseView(raw: string | null): View {
  return raw === 'UAH' || raw === 'USD' ? raw : 'ALL';
}

function Cells({ months, cells, view, target }: { months: string[]; cells: Cell[]; view: View; target?: Target }) {
  return (
    <>
      {months.map((m) => {
        const c = cells.find((x) => x.month === m);
        const editable = c && target && c.currency != null && m >= target.openMonth;
        return (
          <td key={m} className="num">
            {c && editable ? <EditableCell cell={{ ...c, currency: c.currency as string }} target={target} view={view} /> : c ? planText(c.amount, view) : '—'}
          </td>
        );
      })}
    </>
  );
}

function CategoryRows({ cat, months, view, openMonth }: { cat: PlanData['categories'][number]; months: string[]; view: View; openMonth: string | null }) {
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
              <Cells
                months={months}
                cells={s.cells}
                view={view}
                target={openMonth ? { category: cat.category, subcategory: s.subcategory, openMonth } : undefined}
              />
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
              <CategoryRows key={c.category} cat={c} months={data.months} view={view} openMonth={data.open_month} />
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
