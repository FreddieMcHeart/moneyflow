import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError, getCategories, getPlan, putPlanAmount, type PlanLine, type PlanScreen as PlanData } from '../api';
import { useCategoryColour } from '../categoryColour';
import { type View } from '../format';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { clearWriteToken, getWriteToken, setWriteToken } from '../writeToken';
import { useTheme } from '../theme';
import { planText } from './cyclePanels';

type Cell = { month: string; amount: string; currency?: string | null; native?: string | null };
type Target = { category: string; subcategory: string | null; openMonth: string };

const NO_TOKEN = 'Enter the write token to save';

type Skipped = { month: string; currency: string | null };

export function forwardLines(
  cell: Cell & { currency: string },
  target: Target,
  row: Cell[],
  months: string[],
  amount: string,
  scope: Scope,
): { lines: PlanLine[]; skipped: Skipped[] } {
  const lines: PlanLine[] = [];
  const skipped: Skipped[] = [];
  const line = (month: string): PlanLine => ({ month, category: target.category, subcategory: target.subcategory ?? '', currency: cell.currency, amount });
  if (scope === 'only') return { lines: [line(cell.month)], skipped };
  for (const m of months.filter((x) => x >= cell.month)) {
    const c = row.find((x) => x.month === m);
    const noLine = !c || (c.native === null && c.currency !== null);
    if (noLine || c.currency === cell.currency) lines.push(line(m));
    else skipped.push({ month: m, currency: c.currency ?? null });
  }
  return { lines, skipped };
}

function EditableCell({ cell, target, view, months, row }: { cell: Cell & { currency: string }; target: Target; view: View; months: string[]; row: Cell[] }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [token, setToken] = useState<string | null>(null);
  const [tokenDraft, setTokenDraft] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [scope, setScope] = useState<Scope>('only');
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
    setScope('only');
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
    const refetch = () => void Promise.all(['plan', 'cycle', 'months'].map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
    let written = 0;
    try {
      for (const line of forwardLines(cell, target, row, months, draft.trim().replace(',', '.'), scope).lines) {
        await putPlanAmount(line, current);
        written += 1;
      }
      restoreFocus.current = true;
      setEditing(false);
      refetch();
    } catch (e) {
      if (written > 0) refetch(); // months already written must show up, the editor stays open
      if (e instanceof ApiError && e.status === 401) {
        clearWriteToken();
        setToken(null);
      }
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      setPending(false);
    }
  };

  const skipped = scope === 'every' ? forwardLines(cell, target, row, months, '', scope).skipped : [];
  const note = skipped.length
    ? 'Not changed: ' + skipped.map((k) => `${k.month} (plan in ${k.currency ?? 'two lines'})`).join(', ')
    : null;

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
        if (e.key === 'Escape' && !pending) close();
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
        <button type="button" className="btn" disabled={pending} onClick={close}>
          Cancel
        </button>
      </div>
      <div className="plan-editor-row">
        <ScopeSwitch scope={scope} onChange={setScope} />
      </div>
      {note ? <div className="plan-editor-note">{note}</div> : null}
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
            {c && editable ? <EditableCell cell={{ ...c, currency: c.currency as string }} target={target} view={view} months={months} row={cells} /> : c ? planText(c.amount, view) : '—'}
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

type Scope = 'only' | 'every';
type Draft = { category: string; subcategory: string; month: string; amount: string; scope: Scope };
type Opt = [value: string, label: string];

function useWriteTokenState() {
  const [token, setToken] = useState<string | null>(() => getWriteToken());
  const [tokenDraft, setTokenDraft] = useState('');
  const keep = () => {
    const t = tokenDraft.trim();
    if (!t) return;
    setWriteToken(t);
    setToken(t);
    setTokenDraft('');
  };
  const drop = () => {
    clearWriteToken();
    setToken(null);
  };
  return { token, tokenDraft, setTokenDraft, keep, drop };
}

function planLines(d: Draft, months: string[]): PlanLine[] {
  const amount = d.amount.trim().replace(',', '.');
  const from = d.scope === 'every' ? months.filter((m) => m >= d.month) : [d.month];
  return from.map((month) => ({ month, category: d.category, subcategory: d.subcategory, currency: 'UAH', amount }));
}

function Pick({ label, value, options, onChange, placeholder, autoFocus }: { label: string; value: string; options: Opt[]; onChange: (v: string) => void; placeholder?: boolean; autoFocus?: boolean }) {
  return (
    <select className={placeholder ? 'al-select is-placeholder' : 'al-select'} aria-label={label} value={value} autoFocus={autoFocus} onChange={(e) => onChange(e.target.value)}>
      {options.map(([v, l]) => (
        <option key={v} value={v}>
          {l}
        </option>
      ))}
    </select>
  );
}

function ScopeSwitch({ scope, onChange }: { scope: Scope; onChange: (s: Scope) => void }) {
  const btn = (s: Scope, text: string) => (
    <button type="button" className={scope === s ? 'active' : ''} aria-pressed={scope === s} onClick={() => onChange(s)}>
      {text}
    </button>
  );
  return (
    <div className="al-scope" role="group" aria-label="Apply to months">
      {btn('only', 'Only this month')}
      {btn('every', 'Every month from this one')}
    </div>
  );
}

function TokenField({ state }: { state: ReturnType<typeof useWriteTokenState> }) {
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    state.keep();
  };
  return (
    <div className="al-token">
      <div className="al-token-row">
        <input type="password" placeholder="Write token" aria-label="Write token" value={state.tokenDraft} onChange={(e) => state.setTokenDraft(e.target.value)} onKeyDown={onKey} />
        <button type="button" onClick={state.keep}>
          Keep token
        </button>
      </div>
      <span className="al-hint">{NO_TOKEN}</span>
    </div>
  );
}

function subOptions(cats: { category: string; subcategories: (string | null)[] }[], category: string): Opt[] {
  const subs = cats.find((c) => c.category === category)?.subcategories ?? [];
  return [['', 'No subcategory'], ...subs.filter((s): s is string => !!s).map((s): Opt => [s, s])];
}

function useAddSave(months: string[], draft: Draft, tokenState: ReturnType<typeof useWriteTokenState>, onDone: () => void) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const save = async () => {
    if (!tokenState.token || pending || !draft.category) return;
    const refetch = () => void Promise.all(['plan', 'cycle', 'months'].map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
    setPending(true);
    setError(null);
    let written = 0;
    try {
      for (const line of planLines(draft, months)) {
        await putPlanAmount(line, tokenState.token);
        written += 1;
      }
      onDone();
      refetch();
    } catch (e) {
      if (written > 0) refetch(); // months already written must show up, the form stays open
      if (e instanceof ApiError && e.status === 401) tokenState.drop();
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      setPending(false);
    }
  };
  return { save, error, pending };
}

type FormProps = { months: string[]; openMonth: string; draft: Draft; patch: (p: Partial<Draft>) => void; onSaved: () => void; onCancel: () => void };

function AddLineForm({ months, openMonth, draft, patch, onSaved, onCancel }: FormProps) {
  const cats = useQuery({ queryKey: ['categories'], queryFn: getCategories });
  const tokenState = useWriteTokenState();
  const { save, error, pending } = useAddSave(months, draft, tokenState, onSaved);
  const list = cats.data?.categories ?? [];
  const catOpts: Opt[] = [['', 'Choose a category'], ...list.map((c): Opt => [c.category, c.category])];
  const monthOpts = months.filter((m) => m >= openMonth).map((m): Opt => [m, m]);
  return (
    <div className="al-card">
      <div className="al-row">
        <Pick label="Category" value={draft.category} options={catOpts} placeholder={!draft.category} autoFocus onChange={(category) => patch({ category, subcategory: '' })} />
        <Pick label="Subcategory" value={draft.subcategory} options={subOptions(list, draft.category)} onChange={(subcategory) => patch({ subcategory })} />
        <Pick label="Month" value={draft.month} options={monthOpts} onChange={(month) => patch({ month })} />
        <span className={error ? 'al-amount has-error' : 'al-amount'}>
          <input type="text" inputMode="decimal" placeholder="0.00" aria-label="Amount" value={draft.amount} onChange={(e) => patch({ amount: e.target.value })} />
          <span className="al-cur">UAH</span>
        </span>
        <ScopeSwitch scope={draft.scope} onChange={(scope) => patch({ scope })} />
        <div className="al-actions">
          <button type="button" className="al-save" disabled={!tokenState.token || !draft.category || pending} onClick={() => void save()}>
            Save
          </button>
          <button type="button" className="al-cancel" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </div>
      {!tokenState.token ? <TokenField state={tokenState} /> : null}
      {error ? (
        <div className="al-error" role="alert">
          {error}
        </div>
      ) : null}
    </div>
  );
}

export function AddPlanLine({ months, openMonth }: { months: string[]; openMonth: string }) {
  const [open, setOpen] = useState(false);
  const openRef = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  useEffect(() => {
    if (!open && restoreFocus.current) {
      restoreFocus.current = false;
      openRef.current?.focus();
    }
  }, [open]);
  const close = () => {
    restoreFocus.current = true;
    setOpen(false);
  };
  const [draft, setDraft] = useState<Draft>({ category: '', subcategory: '', month: openMonth, amount: '', scope: 'only' });
  const patch = (p: Partial<Draft>) => setDraft((d) => ({ ...d, ...p }));
  // After a successful save the control collapses; the pickers stay in this state for the next line.
  const saved = () => {
    patch({ amount: '' });
    close();
  };
  return (
    <div className="al-wrap">
      {open ? (
        <AddLineForm months={months} openMonth={openMonth} draft={draft} patch={patch} onSaved={saved} onCancel={close} />
      ) : (
        <button type="button" className="al-open" ref={openRef} onClick={() => setOpen(true)}>
          Add a plan line
        </button>
      )}
    </div>
  );
}

function Grid({ data, view }: { data: PlanData; view: View }) {
  return (
    <section className="panel panel-cream panel-plan card-rows" aria-labelledby="plan-ahead">
      <div className="panel-head">
        <h2 id="plan-ahead">Plan ahead</h2>
        <span className="count-pill">{data.categories.length}</span>
      </div>
      {data.rate ? (
        <p className="stat-note">
          USD lines are converted at the NBU rate of {data.rate.day}: {data.rate.rate} UAH. Amounts for months ahead are estimates.
        </p>
      ) : null}
      {data.open_month ? <AddPlanLine months={data.months} openMonth={data.open_month} /> : null}
      <div className="data-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Category</th>
              {data.months.map((m) => (
                <th key={m} className="num" data-open-month={m === data.open_month ? '' : undefined}>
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
  const [theme] = useTheme();
  const query = useQuery({
    queryKey: ['plan', view],
    queryFn: () => getPlan(view),
  });
  return (
    <>
      <header className="headline page-head">
        <div>
          {theme === 'dark' ? <p className="eyebrow">Spending forecast</p> : null}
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
