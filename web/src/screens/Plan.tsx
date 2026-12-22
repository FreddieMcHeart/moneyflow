import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState, useCallback, type KeyboardEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError, getCategories, getPlan, putPlanAmount, putPlanDueDay, type PlanLine, type PlanScreen as PlanData, type PlanSubCell } from '../api';
import { useCategoryColour } from '../categoryColour';
import { type View } from '../format';
import { AnchoredPopover } from '../components/AnchoredPopover';
import { CalendarIcon, ChevronDown, ChevronRight } from '../components/Icons';
import { Select } from '../components/Select';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { clearWriteToken, getWriteToken, setWriteToken } from '../writeToken';
import { planText } from './cyclePanels';

type Cell = { month: string; amount: string; currency?: string | null; native?: string | null };
type Target = { category: string; subcategory: string | null; openMonth: string };

const NO_TOKEN = 'Enter the write token to save';

// no line comes as currency "UAH" with native null; two lines have both null
const hasLine = (c: Cell) => !(c.native === null && c.currency !== null);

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
    if (!c || !hasLine(c) || c.currency === cell.currency) lines.push(line(m));
    else skipped.push({ month: m, currency: c.currency ?? null });
  }
  return { lines, skipped };
}

// only one editor open at a time, also when the next one is opened from the keyboard
function useCloseOnOtherEditor(uid: string, setOpen: (open: boolean) => void) {
  useEffect(() => {
    const other = (e: Event) => {
      if ((e as CustomEvent<string>).detail !== uid) setOpen(false);
    };
    window.addEventListener('mf-plan-editor-open', other);
    return () => window.removeEventListener('mf-plan-editor-open', other);
  }, [uid, setOpen]);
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

  const uid = useId();
  useCloseOnOtherEditor(uid, setEditing);

  const open = () => {
    window.dispatchEvent(new CustomEvent('mf-plan-editor-open', { detail: uid }));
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

  const trigger = (
    <button
      type="button"
      className="plan-amount"
      ref={buttonRef}
      aria-label={`Edit ${target.subcategory ?? 'No subcategory'}, ${cell.month}`}
      aria-haspopup="dialog"
      aria-expanded={editing}
      onClick={editing ? close : open}
    >
      {planText(cell.amount, view)}
    </button>
  );
  if (!editing) return trigger;
  return (
    <>
      {trigger}
      <AnchoredPopover
        anchor={buttonRef}
        label={`Plan amount for ${target.subcategory ?? 'No subcategory'}, ${cell.month}`}
        onDismiss={(by) => {
          if (pending) return;
          if (by === 'key') close();
          else {
            setEditing(false); // a press elsewhere: focus stays where the user put it
            setError(null);
          }
        }}
      >
        <div className="plan-editor">
          <div className="plan-editor-row">
            <span className={error ? 'plan-editor-amount has-error' : 'plan-editor-amount'}>
              <input
                type="text"
                className="field"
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
            <button type="button" className="btn btn-ghost" disabled={pending} onClick={close}>
              Cancel
            </button>
          </div>
          <div className="plan-editor-row">
            <SegmentedScope scope={scope} onChange={setScope} />
          </div>
          {note ? <div className="plan-editor-note">{note}</div> : null}
          {!token ? (
            <div className="plan-editor-row plan-editor-token">
              <input
                type="password"
                className="field"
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
              <button type="button" className="btn btn-secondary" onClick={keepToken}>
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
      </AnchoredPopover>
    </>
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

type DueProps = { category: string; subcategory: string | null; cells: PlanSubCell[]; openMonth: string };

const DAY_OPTIONS: Opt[] = [['', 'No day'], ...Array.from({ length: 31 }, (_, i): Opt => [String(i + 1), String(i + 1)])];

// The button after a subcategory name and its popover. Separate from the amount editor, so a day never moves an amount.
function DueDayButton({ category, subcategory, cells, openMonth }: DueProps) {
  const [open, setOpen] = useState(false);
  const uid = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const pending = useRef(false);
  // a save in flight keeps its popover, or a failure would never be seen
  const closeForOther = useCallback((next: boolean) => {
    if (!pending.current) setOpen(next);
  }, []);
  useCloseOnOtherEditor(uid, closeForOther);
  useEffect(() => {
    if (!open && restoreFocus.current) {
      restoreFocus.current = false;
      buttonRef.current?.focus();
    }
  }, [open]);

  const lines = cells.filter((c) => c.month >= openMonth && hasLine(c)).sort((a, b) => a.month.localeCompare(b.month));
  const shown = lines[0];
  if (!shown) return null;
  const day = shown.due_day ?? null;
  const name = subcategory ?? 'No subcategory';

  const toggle = () => {
    if (pending.current) return;
    if (!open) window.dispatchEvent(new CustomEvent('mf-plan-editor-open', { detail: uid }));
    setOpen(!open);
  };
  const close = () => {
    restoreFocus.current = true;
    setOpen(false);
  };
  // after a save or Cancel: focus goes back to the button unless it has moved to something else meanwhile
  const done = () => {
    const focused = document.activeElement;
    restoreFocus.current = focused === document.body || !!panelRef.current?.contains(focused);
    setOpen(false);
  };

  return (
    <>
      <button
        type="button"
        className={day === null ? 'due-btn' : 'due-btn chip'}
        ref={buttonRef}
        aria-label={`Due day for ${name}: ${day === null ? 'not set' : `day ${day}`}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={toggle}
      >
        {day === null ? <CalendarIcon /> : `day ${day}`}
      </button>
      {open ? (
        <AnchoredPopover
          anchor={buttonRef}
          label={`Due day, ${category} · ${name}`}
          onDismiss={(by) => {
            if (pending.current) return;
            if (by === 'key') close();
            // a press on an option of an open Select list is outside the panel (the list is portalled to body)
            else if (!panelRef.current?.querySelector('[aria-expanded="true"]')) setOpen(false);
          }}
        >
          <div className="due-day" ref={panelRef}>
            <DueDayForm
              category={category}
              subcategory={subcategory}
              months={lines.map((c) => c.month)}
              day={day}
              pendingRef={pending}
              onDone={done}
            />
          </div>
        </AnchoredPopover>
      ) : null}
    </>
  );
}

type DueFormProps = {
  category: string;
  subcategory: string | null;
  months: string[];
  day: number | null;
  pendingRef: { current: boolean };
  onDone: () => void;
};

function DueDayForm({ category, subcategory, months, day, pendingRef, onDone }: DueFormProps) {
  const queryClient = useQueryClient();
  const tokenState = useWriteTokenState();
  const [picked, setPicked] = useState(day === null ? '' : String(day));
  const [month, setMonth] = useState(months[0] ?? '');
  const [scope, setScope] = useState<Scope>('every');
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const save = async () => {
    if (!tokenState.token || pendingRef.current) return;
    pendingRef.current = true; // a ref: it also holds a second click made before the next render
    setPending(true);
    setError(null);
    try {
      const due_day = picked === '' ? null : Number(picked);
      await putPlanDueDay({ month, category, subcategory: subcategory ?? '', due_day, forward: scope === 'every' }, tokenState.token);
      onDone();
      void Promise.all(['plan', 'cycle'].map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) tokenState.drop();
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  };

  return (
    <>
      <div>
        <h3 className="due-title">Due day</h3>
        <div className="due-sub">
          {category} · {subcategory ?? 'No subcategory'}
        </div>
      </div>
      <div className="due-fields">
        <div>
          <span className="due-label">Day</span>
          <Pick label="Day" value={picked} options={DAY_OPTIONS} autoFocus onChange={setPicked} />
        </div>
        <div>
          <span className="due-label">From month</span>
          <Pick label="From month" value={month} options={months.map((m): Opt => [m, m])} onChange={setMonth} />
        </div>
      </div>
      <ScopeSwitch scope={scope} onChange={setScope} />
      <div className="due-notes">
        <div>Day 31 is the last day of a shorter month.</div>
        <div>Plan amounts do not change.</div>
      </div>
      {!tokenState.token ? <TokenField state={tokenState} /> : null}
      {error ? (
        <div className="al-error" role="alert">
          {error}
        </div>
      ) : null}
      <div className="due-actions">
        <button type="button" className="btn btn-secondary" disabled={pending} onClick={onDone}>
          Cancel
        </button>
        <button type="button" className="btn btn-primary" disabled={!tokenState.token || pending} onClick={() => void save()}>
          Save
        </button>
      </div>
    </>
  );
}

function CategoryRows({ cat, months, view, openMonth }: { cat: PlanData['categories'][number]; months: string[]; view: View; openMonth: string | null }) {
  const [open, setOpen] = useState(false);
  const colour = useCategoryColour()(cat.category);
  return (
    <>
      <tr>
        <td className="cat-stripe" style={colour}>
          <button type="button" className="plan-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? <ChevronDown /> : <ChevronRight />}{' '}
            {cat.category}
          </button>
        </td>
        <Cells months={months} cells={cat.cells} view={view} />
      </tr>
      {open
        ? cat.subcategories.map((s, i) => (
            <tr key={s.subcategory ?? 'none-' + i} className="plan-sub" style={colour}>
              <td title={s.subcategory ?? 'No subcategory'}>
                <div className="due-name">
                  <span className="cat-dot" aria-hidden="true" style={colour} />
                  <span className="due-name-text">{s.subcategory ?? 'No subcategory'}</span>
                  {openMonth ? <DueDayButton category={cat.category} subcategory={s.subcategory} cells={s.cells} openMonth={openMonth} /> : null}
                </div>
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

export function useWriteTokenState() {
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
    <Select
      className={placeholder ? 'al-select is-placeholder' : 'al-select'}
      label={label}
      value={value}
      autoFocus={autoFocus}
      placeholder={placeholder ? (options.find(([v]) => v === value)?.[1] ?? '') : undefined}
      options={options.map(([v, l]) => ({ value: v, label: l }))}
      onChange={onChange}
    />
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

// The editor's scope: one horizontal segmented control, one label per line.
function SegmentedScope({ scope, onChange }: { scope: Scope; onChange: (s: Scope) => void }) {
  // roving tabindex: the checked radio is the one tab stop, arrows move the choice
  const radio = (s: Scope, text: string) => (
    <button type="button" role="radio" aria-checked={scope === s} tabIndex={scope === s ? 0 : -1} onClick={() => onChange(s)}>
      {text}
    </button>
  );
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const next: Scope | null = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 'every' : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? 'only' : null;
    if (next === null) return;
    e.preventDefault();
    onChange(next);
    const radios = e.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]');
    radios[next === 'only' ? 0 : 1]?.focus();
  };
  return (
    <div className="segmented" role="radiogroup" aria-label="Apply to months" onKeyDown={onKeyDown}>
      {radio('only', 'This month')}
      {radio('every', 'From this month on')}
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
        <input type="password" className="field" placeholder="Write token" aria-label="Write token" value={state.tokenDraft} onChange={(e) => state.setTokenDraft(e.target.value)} onKeyDown={onKey} />
        <button type="button" className="btn btn-secondary" onClick={state.keep}>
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
          <span className="field-suffix">
            <input type="text" className="field" inputMode="decimal" placeholder="0.00" aria-label="Amount" value={draft.amount} onChange={(e) => patch({ amount: e.target.value })} />
            <span className="field-suffix-unit">UAH</span>
          </span>
        </span>
        <ScopeSwitch scope={draft.scope} onChange={(scope) => patch({ scope })} />
        <div className="al-actions">
          <button type="button" className="btn btn-primary" disabled={!tokenState.token || !draft.category || pending} onClick={() => void save()}>
            Save
          </button>
          <button type="button" className="btn btn-ghost" onClick={onCancel}>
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
        <button type="button" className="btn btn-secondary" ref={openRef} onClick={() => setOpen(true)}>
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
        <span className="chip chip-count">{data.categories.length}</span>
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

// The kit empty state: icon circle, title, one line.
function PlanEmpty() {
  return (
    <div className="empty-state" role="status">
      <span className="empty-icon" aria-hidden="true">
        <CalendarIcon />
      </span>
      <h2 className="empty-title">Nothing here yet</h2>
      <p className="empty-line">Plan lines you add show up here.</p>
    </div>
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
        isEmpty={() => false}
      >
        {(d) => (
          <div className="cycle">{d.categories.length === 0 ? <PlanEmpty /> : <Grid data={d} view={view} />}</div>
        )}
      </QueryState>
    </>
  );
}
