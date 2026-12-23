import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, getCashEdits, getCategories, recordCashEdit, undoCashEdit } from '../api';
import type { AccountRow, CashEdit, CashEditKind } from '../api';
import { ChevronDown, PencilIcon } from '../components/Icons';
import { Select } from '../components/Select';
import { Toast } from '../components/Toast';
import { balance, dayMonth, fromKopecks, isNegative, plain, toKopecks, uahExact } from '../format';
import { SectionHead, Segmented, UndoDialog, errorText, useRefresh } from './accountParts';

const CASH_KEYS = ['accounts', 'cash-edits', 'cycle', 'months', 'transactions', 'plan'];
const NOT_SPENDING = ['Income', 'Debts', 'Investments', 'Credit'];
const KIND: Record<CashEditKind, string> = { spending: 'Spending', income: 'Income', correction: 'Correction' };
const NOTE: Record<CashEditKind, string> = {
  spending: "Counts as spending in this cycle's budget",
  income: "Counts as income in this cycle's budget",
  correction: 'Changes cash and the total, not the budget',
};

// null when the text is not an amount the server takes
function readAmount(text: string): number | null {
  const s = text.replace(/\s/g, '').replace(',', '.');
  return /^\d{1,12}(\.\d{0,2})?$/.test(s) ? toKopecks(s) : null;
}

const signed = (difference: string): string => (isNegative(difference) ? '' : '+') + uahExact(difference);

const secondLine = (e: CashEdit): string =>
  [dayMonth(e.date), ...(e.kind === 'correction' ? ['Cash and total only'] : e.kind === 'income' ? ['Income'] : [e.category, e.subcategory])]
    .filter(Boolean)
    .join(' · ');

function CashEditor({ expected, token, onCancel, onSaved }: { expected: string; token: string; onCancel: () => void; onSaved: (edit: CashEdit) => void }) {
  const queryClient = useQueryClient();
  const [opened] = useState(() => (isNegative(expected) ? '' : plain(expected)));
  const [text, setText] = useState(opened);
  const [chosen, setChosen] = useState<CashEditKind | null>(null);
  const [category, setCategory] = useState('');
  const [subcategory, setSubcategory] = useState('');
  const [error, setError] = useState<string | null>(null);
  // a second click can arrive before the button is disabled
  const sending = useRef(false);
  const categories = useQuery({ queryKey: ['categories'], queryFn: getCategories });

  const counted = readAmount(text);
  const difference = counted === null ? 0 : counted - toKopecks(expected);
  const invalid = counted === null && text !== opened;
  const kinds: CashEditKind[] = difference < 0 ? ['spending', 'correction'] : difference > 0 ? ['income', 'correction'] : [];
  const kind = chosen !== null && kinds.includes(chosen) ? chosen : null;
  const spending = kind === 'spending';
  const usable = (categories.data?.categories ?? []).filter((c) => !NOT_SPENDING.includes(c.category));
  const subs = usable.find((c) => c.category === category)?.subcategories.filter((s): s is string => s !== null) ?? [];
  const ready = kind !== null && (!spending || category !== '');

  const mutation = useMutation({
    mutationFn: (body: Parameters<typeof recordCashEdit>[0]) => recordCashEdit(body, token),
    onSuccess: onSaved,
    onError: async (e) => {
      const now = e instanceof ApiError && e.status === 409 ? /^cash in hand is now (-?\d+(?:\.\d+)?)$/.exec(e.detail)?.[1] : undefined;
      if (now === undefined) return setError(errorText(e));
      await queryClient.invalidateQueries({ queryKey: ['accounts'] });
      setError(`Cash is now ${uahExact(now)}. Check the difference and save again`);
    },
    onSettled: () => {
      sending.current = false;
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (sending.current || !ready || counted === null) return;
    sending.current = true;
    setError(null);
    mutation.mutate({
      counted: fromKopecks(counted),
      expected,
      kind,
      category: spending ? category : null,
      subcategory: spending && subcategory !== '' ? subcategory : null,
    });
  };
  const alert = invalid ? 'Enter an amount of 0 or more, at most 2 decimals' : error;

  return (
    <form className="acct-cash-editor" onSubmit={submit}>
      <div className="acct-fields">
        <div className="field-box">
          <label className="stat-note" htmlFor="acct-cash-amount">
            I have now, UAH
          </label>
          <span className="acct-suffix">
            <input
              id="acct-cash-amount"
              className="field num"
              type="text"
              inputMode="decimal"
              autoFocus
              aria-invalid={invalid}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setError(null);
              }}
            />
            <span className="field-suffix-unit" aria-hidden="true">
              ₴
            </span>
          </span>
        </div>
      </div>
      {alert ? (
        <p role="alert" className="acct-error">
          {alert}
        </p>
      ) : null}
      {counted === null ? null : difference === 0 ? (
        <p className="stat-note">The same as the app has</p>
      ) : (
        <p className="acct-cash-diff">
          {uahExact(fromKopecks(Math.abs(difference)))} {difference < 0 ? 'less' : 'more'} than the app has. What was it?
        </p>
      )}
      {kinds.length === 0 ? null : <Segmented label="What was it" name="cash-kind" value={kind} options={kinds.map((k): [CashEditKind, string] => [k, KIND[k]])} onChange={setChosen} />}
      {kind === null ? null : <p className="stat-note">{NOTE[kind]}</p>}
      {spending ? (
        <div className="acct-fields acct-cash-selects">
          <div className="field-box">
            <span className="stat-note">Category</span>
            <Select
              label="Category"
              value={category}
              options={usable.map((c) => ({ value: c.category, label: c.category }))}
              placeholder="Choose…"
              onChange={(v) => {
                setCategory(v);
                setSubcategory('');
              }}
            />
          </div>
          <div className="field-box">
            <span className="stat-note">Subcategory</span>
            <Select label="Subcategory" value={subcategory} options={[{ value: '', label: 'No subcategory' }, ...subs.map((s) => ({ value: s, label: s }))]} onChange={setSubcategory} />
          </div>
        </div>
      ) : null}
      <div className="acct-cash-actions">
        <button type="button" className="btn btn-secondary" disabled={mutation.isPending} onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn btn-primary" disabled={!ready || mutation.isPending}>
          Save
        </button>
      </div>
    </form>
  );
}

export function CashCard({ cash, sum, token }: { cash: AccountRow | null; sum: string; token: string | null }) {
  const refresh = useRefresh(CASH_KEYS);
  const edits = useQuery({ queryKey: ['cash-edits'], queryFn: getCashEdits });
  const [editing, setEditing] = useState(false);
  const [pastOpen, setPastOpen] = useState(false);
  const [undoing, setUndoing] = useState<CashEdit | null>(null);
  const [saved, setSaved] = useState<{ edit: CashEdit; failed: boolean } | null>(null);
  const [toastBusy, setToastBusy] = useState(false);
  const dismiss = useCallback(() => setSaved(null), []);
  const refocus = useRef(false);
  const pencil = useCallback((el: HTMLButtonElement | null) => {
    if (el && refocus.current) {
      refocus.current = false;
      el.focus();
    }
  }, []);
  const expected = cash?.balance ?? null;
  const open = editing && token !== null && expected !== null;
  const rows = edits.data ?? [];

  const close = () => {
    refocus.current = true;
    setEditing(false);
  };
  const onSaved = (edit: CashEdit) => {
    close();
    setSaved({ edit, failed: false });
    void refresh();
  };
  const undoSaved = async () => {
    if (!saved || !token) return;
    const { edit } = saved;
    setToastBusy(true);
    try {
      await undoCashEdit(edit.id, token);
      setSaved((s) => (s?.edit.id === edit.id ? null : s));
      void refresh();
    } catch {
      setSaved((s) => (s?.edit.id === edit.id ? { edit, failed: true } : s));
    } finally {
      setToastBusy(false);
    }
  };

  return (
    <>
      <section className="panel panel-plain" aria-labelledby="acct-cash">
        <SectionHead id="acct-cash" title="Cash" sum={sum} />
        <ul className="acct-list">
          <li className={open ? 'acct-row acct-cash-row is-editing' : 'acct-row acct-cash-row'} data-testid="cash-account">
            <span className="acct-name acct-label">Cash in hand</span>
            <span className="num acct-amount">{cash && expected !== null ? balance(expected, cash.currency) : '—'}</span>
            {!open && token !== null && expected !== null ? (
              <button ref={pencil} type="button" className="btn btn-secondary btn-icon" aria-label="Edit cash in hand" onClick={() => setEditing(true)}>
                <PencilIcon />
              </button>
            ) : null}
          </li>
        </ul>
        {open ? <CashEditor expected={expected} token={token} onCancel={close} onSaved={onSaved} /> : null}
        {!open && edits.isError ? <p className="stat-note acct-cash-failed">Past edits didn't load</p> : null}
        {!open && rows.length > 0 ? (
          <>
            <button type="button" className="acct-cash-toggle" aria-expanded={pastOpen} onClick={() => setPastOpen((v) => !v)}>
              <span>Past edits</span>
              <span className="num acct-cash-count">{rows.length}</span>
              <ChevronDown />
            </button>
            {pastOpen ? (
              <ul className="acct-list acct-cash-past">
                {rows.map((e) => (
                  <li key={e.id} className="acct-row">
                    <span className="acct-name">
                      {KIND[e.kind]}
                      <span className="stat-note">{secondLine(e)}</span>
                    </span>
                    <span className="num acct-amount">{signed(e.difference)}</span>
                    {token ? (
                      <button type="button" className="btn btn-ghost" onClick={() => setUndoing(e)}>
                        Undo
                      </button>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}
          </>
        ) : null}
      </section>
      {undoing && token ? (
        <UndoDialog
          title="Undo cash edit"
          undo={async () => {
            await undoCashEdit(undoing.id, token);
            setSaved((s) => (s?.edit.id === undoing.id ? null : s));
          }}
          refresh={refresh}
          onClose={() => setUndoing(null)}
        >
          {dayMonth(undoing.date)}: {undoing.kind}, <span className="num">{signed(undoing.difference)}</span>
        </UndoDialog>
      ) : null}
      {saved ? (
        <Toast
          // a failed Undo is a new message with its own 8 s
          key={saved.edit.id + String(saved.failed)}
          message={saved.failed ? 'Undo failed, try again' : `Cash saved, ${uahExact(saved.edit.difference.replace('-', ''))} ${saved.edit.kind}`}
          actionLabel="Undo"
          busy={toastBusy}
          onAction={() => void undoSaved()}
          onDismiss={dismiss}
        />
      ) : null}
    </>
  );
}
