import { useIsMutating, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useId, useReducer, useRef, useState } from 'react';
import { getBankLoad, refusedText, seenAnswerChanged, startBankLoad, type BankLoad as Load } from '../api';
import { balance, dayMonth } from '../format';
import { texts, useTexts } from '../i18n';
import { useIsPhone } from '../useIsPhone';
import { HeldDialog, endingWords, type HeldKind, type HeldRow } from './HeldDialogs';
import { heldReason } from './heldReason';
import { ProgressBar } from './ProgressBar';
import { Toast } from './Toast';
import { makeStale } from '../makeStale';

const KEY = ['bank-load'];
// the last ended run the page has shown: in the cache, so both screens share it
const SHOWN = ['bank-load', 'shown'];

// These come before the rows are saved. Any other can come after it, so the page must not say that nothing changed.
const NOTHING_SAVED = ['token_refused', 'bank_down', 'row_refused', 'not_started'];

const isGoing = (load: Load | undefined): boolean => load?.state === 'starting' || load?.state === 'going';

const clock = (d: Date): string => [d.getHours(), d.getMinutes()].map((n) => String(n).padStart(2, '0')).join(':');

// "today, 07:03", in the time of the device
function when(iso: string): string {
  const d = new Date(iso);
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  const { dates } = texts();
  const day =
    d.toDateString() === new Date().toDateString() ? dates.today
    : d.toDateString() === yesterday.toDateString() ? dates.yesterday
    : dates.dayMonth(d.getDate(), d.getMonth() + 1);
  return dates.dayAndTime(day, clock(d));
}

// every query but the load's own: the numbers on them have moved
const readOthers = (client: QueryClient) => makeStale(client, { predicate: (q) => q.queryKey[0] !== KEY[0] });

function alreadyGoing(load: Load): string {
  return texts().bank.alreadyGoing(load.by === 'button', load.started_at ? clock(new Date(load.started_at)) : null);
}

function errorWords({ error }: Load): string {
  if (error?.code === 'token_refused') return texts().bank.tokenRefused(error.person);
  const errors: Record<string, string> = texts().bank.errors;
  return errors[error?.code ?? 'other'] ?? errors.other!;
}

function doneWords(load: Load, phone: boolean): string {
  const { bank } = texts();
  if (load.state === 'never' || !load.ended_at) return bank.never;
  if (Date.now() - Date.parse(load.ended_at) >= 5 * 60_000) return bank.loaded(when(load.ended_at));
  const added = load.result?.added ?? 0;
  if (phone && load.held.length === 0 && load.result?.balances_ok !== false) return bank.loadedJustNowShort(added);
  return bank.loadedJustNow(added);
}

function Going({ load }: { load: Load }) {
  const t = useTexts();
  const p = load.progress;
  const planned = p && p.step !== null && p.steps !== null ? { step: Math.min(p.step + 1, p.steps), of: p.steps } : null;
  const doing = p?.doing === 'statement' && p.grew ? t.bank.hasMore : p?.doing ? t.bank.doing[p.doing] : null;
  const minutes = p?.minutes_left ?? null;
  return (
    <>
      <span className="bank-title">{planned ? t.bank.step(planned.step, planned.of) : t.bank.starting}</span>
      {planned && doing ? <span className="stat-note bank-doing">{doing}</span> : null}
      {planned && minutes !== null ? <span className="stat-note bank-left">{t.bank.minutesLeft(minutes)}</span> : null}
      <ProgressBar share={p?.share ?? 0} label={t.bank.label} />
    </>
  );
}

type Changed = Load['answers_changed'][number];

function countedWords({ category, subcategory }: Changed): string {
  if (!category) return texts().bank.countedAsSpending;
  return texts().bank.countedIn(category, subcategory);
}

const comment = (words: string | undefined) => (words ? <span className="stat-note bank-comment">{texts().common.quoted(words)}</span> : null);

function Lines({ changed, rows, sending, onSeen, onPress }: {
  changed: Changed[];
  rows: HeldRow[];
  sending: string[];
  onSeen: (id: string) => void;
  onPress: (row: HeldRow, kind: HeldKind) => void;
}) {
  const t = useTexts();
  const id = useId();
  const phone = useIsPhone();
  return (
    <ul className="bank-held">
      {changed.map((line, i) => (
        <li key={line.id}>
          <span id={`${id}-c${i}`} className="num bank-row">
            {(phone ? t.bank.isTransfer : t.bank.isTransferSecondSide)(balance(line.amount, line.currency), dayMonth(line.day))}
          </span>
          <span className="stat-note">{phone ? t.bank.secondSideCame(countedWords(line)) : countedWords(line)}</span>
          {comment(line.comment)}
          <div className="bank-held-actions">
            <button type="button" className="btn btn-secondary" aria-describedby={`${id}-c${i}`} disabled={sending.includes(line.id)} onClick={() => onSeen(line.id)}>
              {t.bank.ok}
            </button>
          </div>
        </li>
      ))}
      {rows.map((row, i) => (
        <li key={row.id}>
          <span id={`${id}-${i}`} className="num bank-row">{t.bank.heldRow(balance(row.amount, row.currency), dayMonth(row.day), row.account)}</span>
          {comment(row.comment)}
          <span className="stat-note">{heldReason(row.reason)}</span>
          {row.reason === 'no_second_side' || row.reason === 'waits_for_rows' ? (
            <div className="bank-held-actions">
              <button type="button" className="btn btn-secondary" aria-describedby={`${id}-${i}`} onClick={() => onPress(row, 'spending')}>
                {t.held.spending}
              </button>
              <button type="button" className="btn btn-secondary" aria-describedby={`${id}-${i}`} onClick={() => onPress(row, 'not-counted')}>
                {t.held.dontCount}
              </button>
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

type Say = (toast: { message: string; failed?: boolean }) => void;

// The window of a held row, what its answers do to the page, and the toast of the card. A screen that can drop the card
// (an error, a turned phone) calls this itself and shows `window` above it, so the window stays with its text.
export function useHeldWindow() {
  const client = useQueryClient();
  const [toast, setToast] = useState<Parameters<Say>[0] | null>(null);
  const dismiss = useCallback(() => setToast(null), []);
  const [answered, answer] = useReducer((n: number) => n + 1, 0);
  const [open, setOpen] = useState<{ row: HeldRow; kind: HeldKind } | null>(null);
  // the row may have been saved, here or on another device
  const reread = () => void makeStale(client);
  const close = () => setOpen(null);
  const end = (said: Parameters<Say>[0]) => {
    close();
    answer();
    setToast(said);
  };

  const [sending, setSending] = useState<string[]>([]);
  // here and not in the card, so that the toast outlives a dropped card
  const seen = async (id: string) => {
    setSending((ids) => [...ids, id]);
    try {
      const next = await seenAnswerChanged(id);
      await client.cancelQueries({ queryKey: KEY, exact: true });
      client.setQueryData(KEY, next);
    } catch (e) {
      setToast({ message: endingWords(e) ?? refusedText(e, texts().held.notSavedTryAgain), failed: true });
      reread();
    }
    setSending((ids) => ids.filter((other) => other !== id));
    answer();
  };

  const dialog = open ? (
    <HeldDialog
      {...open}
      onClose={close}
      onFailed={reread}
      onRefused={(message) => {
        end({ message, failed: true });
        reread();
      }}
      onSaved={async (next, message) => {
        await client.cancelQueries({ queryKey: KEY, exact: true });
        client.setQueryData(KEY, next);
        end({ message });
        void readOthers(client);
      }}
    />
  ) : null;

  const window = (
    <>
      {dialog}
      {toast ? <Toast {...toast} onDismiss={dismiss} /> : null}
    </>
  );
  return { window, answered, sending, seen, say: setToast as Say, press: (row: HeldRow, kind: HeldKind) => setOpen({ row, kind }) };
}

export function BankLoad() {
  const held = useHeldWindow();
  return (
    <>
      <BankCard held={held} />
      {held.window}
    </>
  );
}

export function BankCard({ held }: { held: Omit<ReturnType<typeof useHeldWindow>, 'window'> }) {
  const t = useTexts();
  const client = useQueryClient();
  const phone = useIsPhone();
  const card = useRef<HTMLElement>(null);
  const seen = useRef(held.answered);
  // an answered row takes its button away, so the focus goes to the card
  useEffect(() => {
    if (seen.current === held.answered) return;
    seen.current = held.answered;
    card.current?.focus();
  }, [held.answered]);
  const { data: load } = useQuery({
    queryKey: KEY,
    queryFn: getBankLoad,
    refetchInterval: (q) => (isGoing(q.state.data) ? 3000 : false),
  });
  const start = useMutation<Awaited<ReturnType<typeof startBankLoad>>, Error, string | null>({
    mutationKey: KEY,
    // the run on the page at the press: its error is over when another run is there
    mutationFn: () => startBankLoad(),
    // offline it must fail now, not start a load later
    networkMode: 'always',
    onSuccess: async ({ status, load: next }) => {
      // a GET sent before this answer must not put the old state back
      await client.cancelQueries({ queryKey: KEY, exact: true });
      client.setQueryData(KEY, next);
      if (status === 409) held.say({ message: alreadyGoing(next) });
    },
    // the answer can be lost after the load has started, so ask
    onError: () => makeStale(client, { queryKey: KEY, exact: true }),
  });
  // from the cache, so a press on one screen counts on the other
  const starting = useIsMutating({ mutationKey: KEY }) > 0;

  // "just now" and "today" stop being true on an open page
  const [, tick] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    const t = setInterval(tick, 60_000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (!load) return;
    const ended = load.state === 'done' || load.state === 'failed' ? load.run : null;
    const shown = client.getQueryData<string | null>(SHOWN);
    if (shown !== undefined && (ended === null || ended === shown)) return;
    client.setQueryDefaults(SHOWN, { gcTime: Infinity });
    client.setQueryData(SHOWN, ended);
    if (shown !== undefined) void readOthers(client);
  }, [client, load]);

  if (!load || (load.state === 'never' && !load.can_load)) return null;

  const going = isGoing(load);
  const failed = load.state === 'failed';
  const stale = load.state === 'done' && load.result?.balances_ok === false;
  const waiting = load.held.length;
  const changed = going ? [] : (load.answers_changed ?? []);
  const review = load.state === 'done' && (stale || waiting > 0 || changed.length > 0);
  const startError = start.isError && start.variables === load.run ? refusedText(start.error, t.bank.startFailed) : null;
  const below = failed || stale || waiting > 0 || startError !== null;
  const more = below || changed.length > 0;

  const look = going ? 'panel-plain bank bank-going' : `${review ? 'panel-review' : 'panel-plain'} bank bank-rest${more ? ' bank-more' : ''}${more && !below ? ' bank-top' : ''}`;

  return (
    <section ref={card} tabIndex={-1} className={`panel ${look}`} aria-label={t.bank.label}>
      {going ? (
        <Going load={load} />
      ) : (
        <>
          {load.state === 'never' ? null : <span className={`bank-dot${failed ? ' bank-dot-failed' : review ? ' bank-dot-review' : ''}`} aria-hidden="true" />}
          <div className="bank-text">
            <span className="bank-title">{failed ? errorWords(load) : doneWords(load, phone)}</span>
            {failed ? (
              <p className="stat-note bank-failed">
                {NOTHING_SAVED.includes(load.error?.code ?? '') ? <span>{t.bank.unchanged}</span> : null}
                {load.last_ok_at ? <span>{t.bank.lastGood(when(load.last_ok_at))}</span> : null}
              </p>
            ) : null}
            {stale ? <p className="stat-note">{t.bank.balancesNotUpdated}</p> : null}
            {waiting > 0 ? <p className="stat-note">{t.bank.notLoaded(waiting)}</p> : null}
            {startError ? (
              <p className="stat-note bank-error" role="alert">
                {startError}
              </p>
            ) : null}
          </div>
          {waiting > 0 || changed.length > 0 ? (
            <Lines changed={changed} rows={load.held} sending={held.sending} onSeen={(id) => void held.seen(id)} onPress={held.press} />
          ) : null}
          {load.can_load ? (
            <button type="button" className={`btn ${failed ? 'btn-primary' : 'btn-secondary'}`} disabled={starting} onClick={() => start.mutate(load.run)}>
              {failed ? t.bank.tryAgain : t.bank.loadNow}
            </button>
          ) : null}
        </>
      )}
    </section>
  );
}
