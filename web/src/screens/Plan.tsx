import { useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useContext, useEffect, useId, useRef, useState, useCallback, type KeyboardEvent, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { getCategories, getPlan, putPlanAmount, putPlanDueDay, type IncomeCell, type PlanLine, type PlanScreen as PlanData, type PlanSubCell } from '../api';
import { useCategoryColour } from '../categoryColour';
import { dayMonth, isNegative, isZero, money, MONTHS, plain, planText, signed, toKopecks, typedAmount, type View, parseView, baseCurrency, estimated } from '../format';
import { AnchoredPopover } from '../components/AnchoredPopover';
import { CalendarIcon, ChevronDown, ChevronRight } from '../components/Icons';
import { EmptyHead, EmptyPage } from '../components/EmptyPage';
import { Select } from '../components/Select';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { makeStale } from '../makeStale';

type Cell = { month: string; amount: string; currency?: string | null; native?: string | null; change?: string | null };
type Target = { category: string; subcategory: string | null; openMonth: string };

// no line comes as currency "UAH" with native null; two lines have both null
const hasLine = (c: Cell) => !(c.native === null && c.currency !== null);

const INCOME = 'Income';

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
    setError(null);
    setScope('only');
    setEditing(true);
  };
  const close = () => {
    restoreFocus.current = true;
    setEditing(false);
    setError(null);
  };
  const save = async () => {
    if (pending) return;
    setPending(true);
    setError(null);
    const refetch = () => void makeStale(queryClient);
    let written = 0;
    try {
      for (const line of forwardLines(cell, target, row, months, typedAmount(draft), scope).lines) {
        await putPlanAmount(line);
        written += 1;
      }
      restoreFocus.current = true;
      setEditing(false);
      refetch();
    } catch (e) {
      if (written > 0) refetch(); // months already written must show up, the editor stays open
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
            <button type="button" className="btn btn-primary" disabled={pending} onClick={() => void save()}>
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

// The pill before an amount that differs from the month before: whole units, two decimals under 1, no currency sign.
function Change({ cell, prevMonth }: { cell: Cell; prevMonth: string }) {
  if (!cell.change || isZero(cell.change)) return null;
  const down = isNegative(cell.change);
  const abs = cell.change.replace('-', '');
  const num = toKopecks(abs) < 100 ? plain(abs) : money(abs, 'USD', { whole: true }).slice(1);
  return (
    <span className="plan-change" role="img" aria-label={`${num} ${down ? 'less' : 'more'} than ${prevMonth}`}>
      <span className="plan-change-arrow" aria-hidden="true">{down ? '▼' : '▲'}</span>{' '}
      <span className="plan-change-num" aria-hidden="true">{num}</span>
    </span>
  );
}

function Cells({ months, cells, view, target, total, under }: { months: string[]; cells: Cell[]; view: View; target?: Target; total?: boolean; under?: (cell: Cell) => ReactNode }) {
  return (
    <>
      {months.map((m, i) => {
        const c = cells.find((x) => x.month === m);
        const change = total ? null : (c?.change ?? null);
        const editable = c && target && c.currency != null && m >= target.openMonth;
        return (
          <td key={m} className={change === null ? 'num' : isZero(change) ? 'num is-same' : 'num is-changed'}>
            {c && change !== null ? <Change cell={c} prevMonth={months[i - 1] ?? ''} /> : null}
            {c && editable ? <EditableCell cell={{ ...c, currency: c.currency as string }} target={target} view={view} months={months} row={cells} /> : c ? planText(c.amount, view) : '—'}
            {c ? under?.(c) : null}
          </td>
        );
      })}
    </>
  );
}

// What a save inside a popover needs: the in-flight flag and the way out.
const PopoverShell = createContext<{ pendingRef: { current: boolean }; onDone: () => void } | null>(null);

// One editor button and its popover.
type PopoverButtonProps = {
  className: string;
  name: string;
  face: ReactNode;
  label: string;
  children: ReactNode;
};

function PopoverButton({ className, name, face, label, children }: PopoverButtonProps) {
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
      <button type="button" className={className} ref={buttonRef} aria-label={name} aria-haspopup="dialog" aria-expanded={open} onClick={toggle}>
        {face}
      </button>
      {open ? (
        <AnchoredPopover
          anchor={buttonRef}
          label={label}
          onDismiss={(by) => {
            if (pending.current) return;
            if (by === 'key') close();
            // a press on an option of an open Select list is outside the panel (the list is portalled to body)
            else if (!panelRef.current?.querySelector('[aria-expanded="true"]')) setOpen(false);
          }}
        >
          <div className="due-day" ref={panelRef}>
            <PopoverShell.Provider value={{ pendingRef: pending, onDone: done }}>{children}</PopoverShell.Provider>
          </div>
        </AnchoredPopover>
      ) : null}
    </>
  );
}

type PopoverFormProps = {
  title: string;
  sub: string;
  write: () => Promise<unknown>;
  children: ReactNode;
};

function PopoverForm({ title, sub, write, children }: PopoverFormProps) {
  const { pendingRef, onDone } = useContext(PopoverShell)!;
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const save = async () => {
    if (pendingRef.current) return;
    pendingRef.current = true; // a ref: it also holds a second click made before the next render
    setPending(true);
    setError(null);
    try {
      await write();
      onDone();
      void Promise.all(['plan', 'cycle'].map((k) => makeStale(queryClient, { queryKey: [k] })));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  };

  return (
    <>
      <div>
        <h3 className="due-title">{title}</h3>
        <div className="due-sub">{sub}</div>
      </div>
      {children}
      {error ? (
        <div className="al-error" role="alert">
          {error}
        </div>
      ) : null}
      <div className="due-actions">
        <button type="button" className="btn btn-secondary" disabled={pending} onClick={onDone}>
          Cancel
        </button>
        <button type="button" className="btn btn-primary" disabled={pending} onClick={() => void save()}>
          Save
        </button>
      </div>
    </>
  );
}

type DueProps = { category: string; subcategory: string | null; cells: PlanSubCell[]; openMonth: string };

const DAY_OPTIONS: Opt[] = [['', 'No day'], ...Array.from({ length: 31 }, (_, i): Opt => [String(i + 1), String(i + 1)])];

function DayField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div>
      <span className="due-label">Day</span>
      <Pick label="Day" value={value} options={DAY_OPTIONS} autoFocus onChange={onChange} />
    </div>
  );
}

// The button after a subcategory name and its popover. Separate from the amount editor, so a day never moves an amount.
function DueDayButton({ category, subcategory, cells, openMonth }: DueProps) {
  const lines = cells.filter((c) => c.month >= openMonth && hasLine(c)).sort((a, b) => a.month.localeCompare(b.month));
  const shown = lines[0];
  if (!shown) return null;
  const day = shown.due_day ?? null;
  const name = subcategory ?? 'No subcategory';
  return (
    <PopoverButton
      className={day === null ? 'due-btn' : 'due-btn chip'}
      name={`Due day for ${name}: ${day === null ? 'not set' : `day ${day}`}`}
      face={day === null ? <CalendarIcon /> : `day ${day}`}
      label={`Due day, ${category} · ${name}`}
    >
      <DueDayForm category={category} subcategory={subcategory} months={lines.map((c) => c.month)} day={day} />
    </PopoverButton>
  );
}

type DueFormProps = {
  category: string;
  subcategory: string | null;
  months: string[];
  day: number | null;
};

function DueDayForm({ category, subcategory, months, day }: DueFormProps) {
  const [picked, setPicked] = useState(day === null ? '' : String(day));
  const [month, setMonth] = useState(months[0] ?? '');
  const [scope, setScope] = useState<Scope>('every');
  const write = () =>
    putPlanDueDay({ month, category, subcategory: subcategory ?? '', due_day: picked === '' ? null : Number(picked), forward: scope === 'every' });

  return (
    <PopoverForm title="Due day" sub={`${category} · ${subcategory ?? 'No subcategory'}`} write={write}>
      <div className="due-fields">
        <DayField value={picked} onChange={setPicked} />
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
    </PopoverForm>
  );
}

type PayProps = { source: string | null; cell: IncomeCell; openMonth: string | null };

// The date under an income amount. It is information only: a past month shows it as text.
function PayoutDate({ source, cell, openMonth }: PayProps) {
  if (!hasLine(cell)) return null;
  const date = cell.payout_date ? dayMonth(cell.payout_date) : null;
  if (!openMonth || cell.month < openMonth) return date ? <div className="pay-line pay-date">{date}</div> : null;
  const name = source ?? 'No subcategory';
  return (
    <div className="pay-line">
      <PopoverButton
        className={date ? 'pay-btn pay-date' : 'pay-btn pay-unset'}
        name={`Payout date for ${name}, ${cell.month}: ${date ?? 'not set'}`}
        face={date ?? 'set date'}
        label={`Payout date, ${name}, ${cell.month}`}
      >
        <PayoutForm source={source} cell={cell} />
      </PopoverButton>
    </div>
  );
}

function PayoutForm({ source, cell }: { source: string | null; cell: IncomeCell }) {
  const [day, setDay] = useState(cell.due_day == null ? '' : String(cell.due_day));
  const [paidIn, setPaidIn] = useState(cell.due_prev_month ? 'before' : 'this');
  const [scope, setScope] = useState<Scope>('only');
  const index = Number(cell.month.slice(5, 7)) - 1;
  const months: Opt[] = [
    ['this', `This month (${MONTHS[index]})`],
    ['before', `The month before (${MONTHS[(index + 11) % 12]})`],
  ];
  const write = () =>
    putPlanDueDay({
      month: cell.month,
      category: INCOME,
      subcategory: source ?? '',
      due_day: day === '' ? null : Number(day),
      forward: scope === 'every',
      previous_month: day !== '' && paidIn === 'before',
    });

  return (
    <PopoverForm title="Payout date" sub={`${source ?? 'No subcategory'} · ${cell.month}`} write={write}>
      <div className="due-fields pay-fields">
        <DayField value={day} onChange={setDay} />
        <div>
          <span className="due-label">Month</span>
          <Pick label="Month" value={paidIn} options={months} onChange={setPaidIn} />
        </div>
      </div>
      <ScopeSwitch scope={scope} onChange={setScope} />
      <div className="due-notes">For information only: it opens no cycle and is not shown in Coming up.</div>
      <button type="button" className="pay-remove" onClick={() => setDay('')}>
        Remove the date
      </button>
    </PopoverForm>
  );
}

// One row per plan line name: a category's subcategory, or an income source.
function LineRow({ category, line, className, months, view, openMonth, due }: { category: string; line: PlanData['income'][number]; className: string; months: string[]; view: View; openMonth: string | null; due?: boolean }) {
  const colour = useCategoryColour()(category);
  const name = line.subcategory ?? 'No subcategory';
  return (
    <tr className={className} style={colour}>
      <td title={name}>
        <div className="due-name">
          <span className="cat-dot" aria-hidden="true" style={colour} />
          <span className="due-name-text">{name}</span>
          {due && openMonth ? <DueDayButton category={category} subcategory={line.subcategory} cells={line.cells} openMonth={openMonth} /> : null}
        </div>
      </td>
      <Cells
        months={months}
        cells={line.cells}
        view={view}
        target={openMonth ? { category, subcategory: line.subcategory, openMonth } : undefined}
        // rows with no due day are the income sources
        under={due ? undefined : (c) => <PayoutDate source={line.subcategory} cell={c as IncomeCell} openMonth={openMonth} />}
      />
    </tr>
  );
}

// The label over a block of rows. Empty cells, not a colSpan, keep the first column pinned and the gaps between months.
function SectionRow({ label, months }: { label: string; months: string[] }) {
  return (
    <tr className="plan-section">
      <td>{label}</td>
      {months.map((m) => (
        <td key={m} />
      ))}
    </tr>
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
        ? cat.subcategories.map((sub, i) => (
            <LineRow key={sub.subcategory ?? 'none-' + i} className="plan-sub" category={cat.category} line={sub} months={months} view={view} openMonth={openMonth} due />
          ))
        : null}
    </>
  );
}

type Scope = 'only' | 'every';
type Draft = { category: string; subcategory: string; month: string; amount: string; scope: Scope };
type Opt = [value: string, label: string];

function planLines(d: Draft, months: string[]): PlanLine[] {
  const amount = typedAmount(d.amount);
  const from = d.scope === 'every' ? [d.month, ...months.filter((m) => m > d.month)] : [d.month];
  return from.map((month) => ({ month, category: d.category, subcategory: d.subcategory, currency: baseCurrency(), amount }));
}

function yearFrom(first: string): string[] {
  const [year = 0, month = 1] = first.split('-').map(Number);
  return Array.from({ length: 12 }, (_, i) => {
    const at = month - 1 + i;
    return `${year + Math.floor(at / 12)}-${String((at % 12) + 1).padStart(2, '0')}`;
  });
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

function subOptions(cats: { category: string; subcategories: (string | null)[] }[], category: string): Opt[] {
  const subs = cats.find((c) => c.category === category)?.subcategories ?? [];
  return [['', 'No subcategory'], ...subs.filter((s): s is string => !!s).map((s): Opt => [s, s])];
}

function useAddSave(months: string[], draft: Draft, onDone: () => void) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const save = async () => {
    if (pending || !draft.category) return;
    if (draft.category === INCOME && !draft.subcategory) return;
    const refetch = () => void makeStale(queryClient);
    setPending(true);
    setError(null);
    let written = 0;
    try {
      for (const line of planLines(draft, months)) {
        await putPlanAmount(line);
        written += 1;
      }
      onDone();
      refetch();
    } catch (e) {
      if (written > 0) refetch(); // months already written must show up, the form stays open
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      setPending(false);
    }
  };
  return { save, error, pending };
}

type FormProps = { income: boolean; sources: (string | null)[]; months: string[]; openMonth: string; draft: Draft; patch: (p: Partial<Draft>) => void; onSaved: () => void; onCancel: () => void };

function AddLineForm({ income, sources, months, openMonth, draft, patch, onSaved, onCancel }: FormProps) {
  const cats = useQuery({ queryKey: ['categories'], queryFn: getCategories });
  const { save, error, pending } = useAddSave(months, draft, onSaved);
  const list = cats.data?.categories ?? [];
  const catOpts: Opt[] = [['', 'Choose a category'], ...list.filter((c) => c.category !== INCOME).map((c): Opt => [c.category, c.category])];
  // the categories list hides a name long unused, so the plan's own sources are joined in
  const names = [...(list.find((c) => c.category === INCOME)?.subcategories ?? []), ...sources].filter((n): n is string => !!n);
  const sourceOpts: Opt[] = [['', 'Choose a source'], ...[...new Set(names)].map((n): Opt => [n, n])];
  const monthOpts = [...new Set([...yearFrom(openMonth), ...months.filter((m) => m >= openMonth)])].sort().map((m): Opt => [m, m]);
  return (
    <div className="al-card">
      <div className="al-row">
        {income ? (
          <>
            <span className="al-fixed">{INCOME}</span>
            <Pick label="Source" value={draft.subcategory} options={sourceOpts} placeholder={!draft.subcategory} autoFocus onChange={(subcategory) => patch({ subcategory })} />
          </>
        ) : (
          <>
            <Pick label="Category" value={draft.category} options={catOpts} placeholder={!draft.category} autoFocus onChange={(category) => patch({ category, subcategory: '' })} />
            <Pick label="Subcategory" value={draft.subcategory} options={subOptions(list, draft.category)} onChange={(subcategory) => patch({ subcategory })} />
          </>
        )}
        <Pick label="Month" value={draft.month} options={monthOpts} onChange={(month) => patch({ month })} />
        <span className={error ? 'al-amount has-error' : 'al-amount'}>
          <span className="field-suffix">
            <input type="text" className="field" inputMode="decimal" placeholder="0.00" aria-label="Amount" value={draft.amount} onChange={(e) => patch({ amount: e.target.value })} />
            <span className="field-suffix-unit">{baseCurrency()}</span>
          </span>
        </span>
        <ScopeSwitch scope={draft.scope} onChange={(scope) => patch({ scope })} />
        <div className="al-actions">
          <button type="button" className="btn btn-primary" disabled={!draft.category || (income && !draft.subcategory) || pending} onClick={() => void save()}>
            Save
          </button>
          <button type="button" className="btn btn-ghost" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </div>
      {error ? (
        <div className="al-error" role="alert">
          {error}
        </div>
      ) : null}
    </div>
  );
}

type AddKind = 'spending' | 'income';
const ADD_LABEL: Record<AddKind, string> = { spending: 'Add a plan line', income: 'Add income' };

export function AddPlanLine({ months, openMonth, sources = [] }: { months: string[]; openMonth: string; sources?: (string | null)[] }) {
  const [open, setOpen] = useState<AddKind | null>(null);
  const buttons = useRef<Partial<Record<AddKind, HTMLButtonElement | null>>>({});
  const restoreFocus = useRef<AddKind | null>(null);
  useEffect(() => {
    if (!open && restoreFocus.current) {
      buttons.current[restoreFocus.current]?.focus();
      restoreFocus.current = null;
    }
  }, [open]);
  const close = () => {
    restoreFocus.current = open;
    setOpen(null);
  };
  const empty = (category: string): Draft => ({ category, subcategory: '', month: openMonth, amount: '', scope: 'only' });
  const [drafts, setDrafts] = useState<Record<AddKind, Draft>>(() => ({ spending: empty(''), income: empty(INCOME) }));
  const patch = (kind: AddKind, p: Partial<Draft>) => setDrafts((d) => ({ ...d, [kind]: { ...d[kind], ...p } }));
  // After a successful save the control collapses; the pickers stay in this state for the next line.
  const saved = (kind: AddKind) => {
    patch(kind, { amount: '' });
    close();
  };
  const trigger = (kind: AddKind) => (
    <button
      type="button"
      className="btn btn-secondary"
      ref={(el) => {
        buttons.current[kind] = el;
      }}
      onClick={() => setOpen(kind)}
    >
      {ADD_LABEL[kind]}
    </button>
  );
  return (
    <div className="al-wrap">
      {open ? (
        <AddLineForm
          key={open}
          income={open === 'income'}
          sources={sources}
          months={months}
          openMonth={openMonth}
          draft={drafts[open]}
          patch={(p) => patch(open, p)}
          onSaved={() => saved(open)}
          onCancel={close}
        />
      ) : (
        <div className="al-buttons">
          {trigger('spending')}
          {trigger('income')}
        </div>
      )}
    </div>
  );
}

// The month's header card; with a left amount it says what remains of the expected income.
function MonthCard({ month, left, view }: { month: string; left: string | undefined; view: View }) {
  if (left === undefined) return <span className="plan-month">{month}</span>;
  const short = isNegative(left);
  const text = signed(left, view);
  return (
    <span className={short ? 'plan-month is-short' : 'plan-month'}>
      {month}
      <span className={short || isZero(left) ? 'plan-left' : 'plan-left is-plus'}>{estimated(text, view)}</span>
      <span className="plan-left-note">left after plan</span>
    </span>
  );
}

// One card with and without lines: the add form keeps its state and focus when the first line comes in.
function PlanCard({ data, view }: { data: PlanData; view: View }) {
  const empty = data.categories.length === 0 && data.income.length === 0;
  if (empty && !data.open_month) return <NoMonth />;
  return (
    <section className={empty ? 'panel empty-page' : 'panel panel-cream panel-plan card-rows'} aria-labelledby="plan-ahead">
      {empty ? (
        <EmptyHead id="plan-ahead" icon={<CalendarIcon size={24} />} title="No plan lines yet" lines={['Add what you expect to spend or get in a month.']} />
      ) : (
        <GridHead data={data} />
      )}
      {data.open_month ? <AddPlanLine months={data.months} openMonth={data.open_month} sources={data.income.map((x) => x.subcategory)} /> : null}
      {empty ? null : <Grid data={data} view={view} />}
    </section>
  );
}

function GridHead({ data }: { data: PlanData }) {
  return (
    <>
      <div className="panel-head">
        <h2 id="plan-ahead">Plan ahead</h2>
        <span className="chip chip-count">{data.categories.length}</span>
      </div>
      {data.rate ? (
        <p className="stat-note">
          USD lines are converted at the NBU rate of {data.rate.day}: {data.rate.rate} UAH. Amounts for months ahead are estimates.
        </p>
      ) : null}
    </>
  );
}

function Grid({ data, view }: { data: PlanData; view: View }) {
  return (
    <div className="data-table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>Category</th>
            {data.months.map((m) => (
              <th key={m} className="num" data-open-month={m === data.open_month ? '' : undefined}>
                <MonthCard month={m} left={data.left.find((c) => c.month === m)?.amount} view={view} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <SectionRow label="Expected income" months={data.months} />
          {data.income.map((x, i) => (
            <LineRow key={x.subcategory ?? 'none-' + i} className="plan-source" category={INCOME} line={x} months={data.months} view={view} openMonth={data.open_month} />
          ))}
          {data.income.length || data.left.length ? (
            <tr className="plan-total">
              <td>Expected income</td>
              <Cells months={data.months} cells={data.income_total} view={view} total />
            </tr>
          ) : null}
          <SectionRow label="Planned spending" months={data.months} />
          {data.categories.map((c) => (
            <CategoryRows key={c.category} cat={c} months={data.months} view={view} openMonth={data.open_month} />
          ))}
          <tr className="plan-total">
            <td>Total planned</td>
            <Cells months={data.months} cells={data.total} view={view} total />
          </tr>
        </tbody>
      </table>
    </div>
  );
}

// A line needs a month, so without an open one there is nothing to add.
function NoMonth() {
  return (
    <div role="status">
      <EmptyPage icon={<CalendarIcon size={24} />} title="A month comes first" lines={['Plan lines belong to a month, and no month is open yet. This cycle shows what to do next.']}>
        <Link className="btn btn-secondary" to="/">
          Open This cycle
        </Link>
      </EmptyPage>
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
          <div className="cycle">
            <PlanCard data={d} view={view} />
          </div>
        )}
      </QueryState>
    </>
  );
}
