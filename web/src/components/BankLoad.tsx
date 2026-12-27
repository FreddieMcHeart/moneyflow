import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useReducer, useState } from 'react';
import { getBankLoad, refusedText, startBankLoad, type BankLoad as Load } from '../api';
import { MONTHS, balance, dayMonth } from '../format';
import { useIsPhone } from '../useIsPhone';
import { ProgressBar } from './ProgressBar';
import { Toast } from './Toast';

const KEY = ['bank-load'];
// the last ended run the page has shown: in the cache, so both screens share it
const SHOWN = ['bank-load', 'shown'];

const DOING = { statement: 'Waiting for the bank, it answers once a minute', balances: 'Reading the balances', save: 'Saving the new transactions' };

const ERRORS: Record<string, string> = {
  bank_down: 'The bank did not answer',
  row_refused: 'MoneyFlow could not save the new transactions',
  stopped: 'The load stopped halfway',
  not_started: 'The load could not be started',
  database: 'The database did not answer',
  other: 'Something went wrong',
};

// These come before the rows are saved. Any other can come after it, so the page must not say that nothing changed.
const NOTHING_SAVED = ['token_refused', 'bank_down', 'row_refused', 'not_started'];

const REASONS: Record<string, string> = {
  no_second_side: 'A transfer with no second side',
  waits_for_rows: "A transfer, waiting for new rows on the other person's card",
  second_side_late: 'Its second side came after it was counted as spending',
  sides_differ: 'Its two sides do not match',
  not_in_a_month: 'Its day is outside every month',
  debt_over: 'It pays back more than is owed',
  other: 'MoneyFlow could not place it',
};

const isGoing = (load: Load | undefined): boolean => load?.state === 'starting' || load?.state === 'going';

const clock = (d: Date): string => [d.getHours(), d.getMinutes()].map((n) => String(n).padStart(2, '0')).join(':');

// "today, 07:03", in the time of the device
function when(iso: string): string {
  const d = new Date(iso);
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  const day =
    d.toDateString() === new Date().toDateString() ? 'today'
    : d.toDateString() === yesterday.toDateString() ? 'yesterday'
    : `${d.getDate()} ${MONTHS[d.getMonth()]}`;
  return `${day}, ${clock(d)}`;
}

function alreadyGoing(load: Load): string {
  const who = load.by === 'button' ? 'it was started by hand' : 'the schedule started it';
  return `A load is already going, ${who}${load.started_at ? ` at ${clock(new Date(load.started_at))}` : ''}`;
}

function errorWords({ error }: Load): string {
  if (error?.code === 'token_refused') return `The bank did not accept the key${error.person ? ` of ${error.person}` : ''}`;
  return ERRORS[error?.code ?? 'other'] ?? ERRORS.other;
}

function doneWords(load: Load, phone: boolean): string {
  if (load.state === 'never' || !load.ended_at) return 'The bank has not been loaded yet';
  if (Date.now() - Date.parse(load.ended_at) >= 5 * 60_000) return `Bank loaded ${when(load.ended_at)}`;
  const added = load.result?.added ?? 0;
  const count = added || 'no';
  if (phone && load.held.length === 0 && load.result?.balances_ok !== false) return `Loaded just now, ${count} new`;
  return `Bank loaded just now, ${count} new transaction${added === 1 ? '' : 's'}`;
}

function Going({ load }: { load: Load }) {
  const p = load.progress;
  const planned = p && p.step !== null && p.steps !== null ? { step: Math.min(p.step + 1, p.steps), of: p.steps } : null;
  const doing = p?.doing === 'statement' && p.grew ? 'The bank has more to load' : p?.doing ? DOING[p.doing] : null;
  const minutes = p?.minutes_left ?? null;
  return (
    <section className="panel panel-plain bank bank-going" aria-label="Bank load">
      <span className="bank-title">{planned ? `Step ${planned.step} of ${planned.of}` : 'Starting the load'}</span>
      {planned && doing ? <span className="stat-note bank-doing">{doing}</span> : null}
      {planned && minutes !== null ? <span className="stat-note bank-left">{`about ${minutes} minute${minutes === 1 ? '' : 's'} left`}</span> : null}
      <ProgressBar share={p?.share ?? 0} label="Bank load" />
    </section>
  );
}

export function BankLoad() {
  const client = useQueryClient();
  const phone = useIsPhone();
  const { data: load } = useQuery({
    queryKey: KEY,
    queryFn: getBankLoad,
    refetchInterval: (q) => (isGoing(q.state.data) ? 3000 : false),
  });
  const [toast, setToast] = useState<string | null>(null);
  const dismiss = useCallback(() => setToast(null), []);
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
      if (status === 409) setToast(alreadyGoing(next));
    },
    // the answer can be lost after the load has started, so ask
    onError: () => client.invalidateQueries({ queryKey: KEY, exact: true }),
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
    if (shown !== undefined) void client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== KEY[0] });
  }, [client, load]);

  if (!load || (load.state === 'never' && !load.can_load)) return null;

  const failed = load.state === 'failed';
  const stale = load.state === 'done' && load.result?.balances_ok === false;
  const held = load.held.length;
  const review = load.state === 'done' && (stale || held > 0);
  const startError = start.isError && start.variables === load.run ? refusedText(start.error, 'The load could not be started') : null;
  const more = failed || stale || held > 0 || startError !== null;

  return (
    <>
      {isGoing(load) ? (
        <Going load={load} />
      ) : (
        <section className={`panel ${review ? 'panel-review' : 'panel-plain'} bank bank-rest${more ? ' bank-more' : ''}`} aria-label="Bank load">
          {load.state === 'never' ? null : <span className={`bank-dot${failed ? ' bank-dot-failed' : review ? ' bank-dot-review' : ''}`} aria-hidden="true" />}
          <div className="bank-text">
            <span className="bank-title">{failed ? errorWords(load) : doneWords(load, phone)}</span>
            {failed ? (
              <p className="stat-note bank-failed">
                {NOTHING_SAVED.includes(load.error?.code ?? '') ? <span>Your data has not changed. </span> : null}
                {load.last_ok_at ? <span>{`Last good load: ${when(load.last_ok_at)}`}</span> : null}
              </p>
            ) : null}
            {stale ? <p className="stat-note">Balances were not updated</p> : null}
            {held > 0 ? <p className="stat-note">{held === 1 ? '1 transaction is not loaded' : `${held} transactions are not loaded`}</p> : null}
            {startError ? (
              <p className="stat-note bank-error" role="alert">
                {startError}
              </p>
            ) : null}
          </div>
          {held > 0 ? (
            <ul className="bank-held">
              {load.held.map((row, i) => (
                <li key={i}>
                  <span className="num bank-row">{`${balance(row.amount, row.currency)} on ${dayMonth(row.day)}, ${row.account}`}</span>
                  <span className="stat-note">{REASONS[row.reason] ?? REASONS.other}</span>
                </li>
              ))}
            </ul>
          ) : null}
          {load.can_load ? (
            <button type="button" className={`btn ${failed ? 'btn-primary' : 'btn-secondary'}`} disabled={starting} onClick={() => start.mutate(load.run)}>
              {failed ? 'Try again' : 'Load now'}
            </button>
          ) : null}
        </section>
      )}
      {toast ? <Toast message={toast} onDismiss={dismiss} /> : null}
    </>
  );
}
