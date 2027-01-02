import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, getCashEdits, getCategories, recordCashEdit, undoCashEdit, loadFailed, refusedText } from '../api';
import type { AccountRow, CashEdit, CashEditKind } from '../api';
import { ChevronDown, PencilIcon } from '../components/Icons';
import { Select } from '../components/Select';
import { Toast } from '../components/Toast';
import { balance, baseCurrency, currencySign, dayMonth, fromKopecks, isNegative, plain, toKopecks, typedAmount, uahExact } from '../format';
import { texts, useTexts } from '../i18n';
import { SectionHead, Segmented, UndoDialog, errorText, useRefresh } from './accountParts';
import { makeStale } from '../makeStale';

// eslint-disable-next-line no-restricted-syntax -- category names from the server, compared, never shown from here
const NOT_SPENDING = ['Income', 'Debts', 'Investments', 'Credit'];

// null when the text is not an amount the server takes
function readAmount(text: string): number | null {
  const s = typedAmount(text);
  return /^\d{1,12}(\.\d{0,2})?$/.test(s) ? toKopecks(s) : null;
}

const signed = (difference: string): string => (isNegative(difference) ? '' : '+') + uahExact(difference);

const secondLine = (e: CashEdit): string =>
  [dayMonth(e.date), ...(e.kind === 'correction' ? [texts().cash.cashAndTotalOnly] : e.kind === 'income' ? [texts().cash.income] : [e.category, e.subcategory])]
    .filter(Boolean)
    .join(' · ');

function CashEditor({ expected, onCancel, onSaved }: { expected: string; onCancel: () => void; onSaved: (edit: CashEdit) => void }) {
  const t = useTexts();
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
    mutationFn: (body: Parameters<typeof recordCashEdit>[0]) => recordCashEdit(body),
    onSuccess: onSaved,
    onError: async (e) => {
      const now = e instanceof ApiError && e.status === 409 ? /^cash in hand is now (-?\d+(?:\.\d+)?)$/.exec(e.detail)?.[1] : undefined;
      if (now === undefined) return setError(errorText(e));
      await makeStale(queryClient, { queryKey: ['accounts'] });
      setError(texts().cash.cashIsNow(uahExact(now)));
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
  const alert = invalid ? t.cash.badAmount : error;

  return (
    <form className="acct-cash-editor" onSubmit={submit}>
      <div className="acct-fields">
        <div className="field-box">
          <label className="stat-note" htmlFor="acct-cash-amount">
            {t.cash.iHaveNow(baseCurrency())}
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
              {currencySign(baseCurrency())}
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
        <p className="stat-note">{t.cash.same}</p>
      ) : (
        <p className="acct-cash-diff">
          {(difference < 0 ? t.cash.less : t.cash.more)(uahExact(fromKopecks(Math.abs(difference))))}
        </p>
      )}
      {kinds.length === 0 ? null : <Segmented label={t.cash.whatWasIt} name="cash-kind" value={kind} options={kinds.map((k): [CashEditKind, string] => [k, t.cash.kinds[k]])} onChange={setChosen} />}
      {kind === null ? null : <p className="stat-note">{t.cash.notes[kind]}</p>}
      {spending ? (
        <div className="acct-fields acct-cash-selects">
          <div className="field-box">
            <span className="stat-note">{t.txFields.category}</span>
            <Select
              label={t.txFields.category}
              value={category}
              options={usable.map((c) => ({ value: c.category, label: c.category }))}
              placeholder={t.txFields.choose}
              onChange={(v) => {
                setCategory(v);
                setSubcategory('');
              }}
            />
          </div>
          <div className="field-box">
            <span className="stat-note">{t.txFields.subcategory}</span>
            <Select label={t.txFields.subcategory} value={subcategory} options={[{ value: '', label: t.cash.noSubcategory }, ...subs.map((s) => ({ value: s, label: s }))]} onChange={setSubcategory} />
          </div>
        </div>
      ) : null}
      <div className="acct-cash-actions">
        <button type="button" className="btn btn-secondary" disabled={mutation.isPending} onClick={onCancel}>
          {t.common.cancel}
        </button>
        <button type="submit" className="btn btn-primary" disabled={!ready || mutation.isPending}>
          {t.common.save}
        </button>
      </div>
    </form>
  );
}

export function CashCard({ cash, sum }: { cash: AccountRow | null; sum: string }) {
  const t = useTexts();
  const refresh = useRefresh();
  const edits = useQuery({ queryKey: ['cash-edits'], queryFn: getCashEdits });
  const [editing, setEditing] = useState(false);
  const [pastOpen, setPastOpen] = useState(false);
  const [undoing, setUndoing] = useState<CashEdit | null>(null);
  const [saved, setSaved] = useState<{ edit: CashEdit; failure: string | null } | null>(null);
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
  const open = editing && expected !== null;
  const rows = edits.data ?? [];

  const close = () => {
    refocus.current = true;
    setEditing(false);
  };
  const onSaved = (edit: CashEdit) => {
    close();
    setSaved({ edit, failure: null });
    void refresh();
  };
  const undoSaved = async () => {
    if (!saved) return;
    const { edit } = saved;
    setToastBusy(true);
    try {
      await undoCashEdit(edit.id);
      setSaved((s) => (s?.edit.id === edit.id ? null : s));
      void refresh();
    } catch (e) {
      setSaved((s) => (s?.edit.id === edit.id ? { edit, failure: refusedText(e, texts().cash.undoFailed) } : s));
    } finally {
      setToastBusy(false);
    }
  };

  return (
    <>
      <section className="panel panel-plain" aria-labelledby="acct-cash">
        <SectionHead id="acct-cash" title={t.cash.title} sum={sum} />
        <ul className="acct-list">
          <li className={open ? 'acct-row acct-cash-row is-editing' : 'acct-row acct-cash-row'} data-testid="cash-account">
            <span className="acct-name acct-label">{t.cash.inHand}</span>
            <span className="num acct-amount">{cash && expected !== null ? balance(expected, cash.currency) : '—'}</span>
            {!open && expected !== null ? (
              <button ref={pencil} type="button" className="btn btn-secondary btn-icon" aria-label={t.cash.editInHand} onClick={() => setEditing(true)}>
                <PencilIcon />
              </button>
            ) : null}
          </li>
        </ul>
        {open ? <CashEditor expected={expected} onCancel={close} onSaved={onSaved} /> : null}
        {!open && loadFailed(edits) ? <p className="stat-note acct-cash-failed">{t.cash.pastFailed}</p> : null}
        {!open && rows.length > 0 ? (
          <>
            <button type="button" className="acct-cash-toggle" aria-expanded={pastOpen} onClick={() => setPastOpen((v) => !v)}>
              <span>{t.cash.pastEdits}</span>
              <span className="num acct-cash-count">{rows.length}</span>
              <ChevronDown />
            </button>
            {pastOpen ? (
              <ul className="acct-list acct-cash-past">
                {rows.map((e) => (
                  <li key={e.id} className="acct-row">
                    <span className="acct-name">
                      {t.cash.kinds[e.kind]}
                      <span className="stat-note">{secondLine(e)}</span>
                    </span>
                    <span className="num acct-amount">{signed(e.difference)}</span>
                    <button type="button" className="btn btn-ghost" onClick={() => setUndoing(e)}>
                      {t.cash.undo}
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </>
        ) : null}
      </section>
      {undoing ? (
        <UndoDialog
          title={t.cash.undoTitle}
          undo={async () => {
            await undoCashEdit(undoing.id);
            setSaved((s) => (s?.edit.id === undoing.id ? null : s));
          }}
          refresh={refresh}
          onClose={() => setUndoing(null)}
        >
          {t.cash.undoLine[undoing.kind](dayMonth(undoing.date), signed(undoing.difference), (words) => (
            <span className="num">{words}</span>
          ))}
        </UndoDialog>
      ) : null}
      {saved ? (
        <Toast
          // a failed Undo is a new message with its own 8 s
          key={saved.edit.id + String(saved.failure !== null)}
          message={saved.failure !== null ? saved.failure : t.cash.saved[saved.edit.kind](uahExact(saved.edit.difference.replace('-', '')))}
          actionLabel={t.cash.undo}
          busy={toastBusy}
          onAction={() => void undoSaved()}
          onDismiss={dismiss}
        />
      ) : null}
    </>
  );
}
