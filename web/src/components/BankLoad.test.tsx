import { QueryClient, QueryClientProvider, onlineManager, useQuery } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { BankLoad as Load } from '../api';
import { NO_BANK, at, doneLoad, failedLoad, goingLoad } from '../test/bankLoad';
import { json, stubMedia } from '../test/salary';
import { BankLoad } from './BankLoad';

// MF-54/T4 (red). The card of the bank load: words from the plan's "What it shows", behaviour from "Behaviour".
// The clock is fixed at 10 Jan 2030, 12:00 local time.

type Answer = () => Response | Promise<Response>;

let get: Answer;
let post: Answer;
let calls: { url: string; method: string; headers: Record<string, string> }[];
let visibility: DocumentVisibilityState;

const answers = (load: Load, status = 200): Answer => () => json(load, status);
const gets = () => calls.filter((c) => c.method === 'GET').length;
const posts = () => calls.filter((c) => c.method === 'POST');

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2030, 0, 10, 12, 0, 0));
  calls = [];
  visibility = 'visible';
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);
  get = answers(NO_BANK);
  post = () => Promise.reject(new Error('no POST expected'));
  stubMedia();
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    calls.push({ url, method, headers: (init?.headers ?? {}) as Record<string, string> });
    if (url !== '/api/bank-load') return Promise.reject(new Error('unexpected url ' + url));
    return Promise.resolve((method === 'POST' ? post : get)());
  }));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const settle = async () => {
  for (let i = 0; i < 5; i++) await pass(1);
};
const see = async (next: DocumentVisibilityState) => {
  visibility = next;
  act(() => { document.dispatchEvent(new Event('visibilitychange', { bubbles: true })); });
  await settle();
};
const comeBack = async () => {
  await see('hidden');
  await see('visible');
};

const newClient = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const mount = (client = newClient()) => render(<QueryClientProvider client={client}><BankLoad /></QueryClientProvider>);
async function show(load?: Load) {
  if (load) get = answers(load);
  const view = mount();
  await settle();
  return view;
}

// all the text of the page, every kind of space as one plain space
const page = () => (document.body.textContent ?? '').replace(/\s+/g, ' ');
const button = (name: string) => screen.queryByRole('button', { name });
const anyButton = () => screen.queryAllByRole('button');
const bar = () => screen.getByRole('progressbar');
const press = async (name = 'Load now') => {
  fireEvent.click(screen.getByRole('button', { name }));
  await settle();
};

const REST = doneLoad(at(10, 7, 3));

describe('BankLoad: a run that is going', () => {
  it.each([
    [0, 'Step 1 of 6'],
    [2, 'Step 3 of 6'],
    [5, 'Step 6 of 6'],
    [6, 'Step 6 of 6'],
  ])('%i finished steps of 6 read "%s"', async (step, words) => {
    await show(goingLoad({ step }));
    expect(page()).toContain(words);
    expect(anyButton()).toHaveLength(0);
  });

  it.each([[0.44, '44'], [0, '0'], [1, '100']])('the bar at share %s has aria-valuenow %s', async (share, value) => {
    await show(goingLoad({ share }));
    expect(bar()).toHaveAttribute('aria-valuenow', value);
  });

  it.each([
    ['starting', { state: 'starting' as const }],
    ['going with no plan yet', { state: 'going' as const }],
  ])('%s: "Starting the load", an empty bar, no minutes, no button', async (_name, over) => {
    await show(goingLoad({ step: null, steps: null, share: 0, doing: null, minutes_left: null }, over));
    expect(page()).toContain('Starting the load');
    expect(bar()).toHaveAttribute('aria-valuenow', '0');
    expect(page()).not.toMatch(/Step |minute/);
    expect(anyButton()).toHaveLength(0);
  });

  it.each([
    ['statement', 'Waiting for the bank, it answers once a minute'],
    ['balances', 'Reading the balances'],
    ['save', 'Saving the new transactions'],
  ] as const)('doing %s reads "%s"', async (doing, words) => {
    await show(goingLoad({ doing }));
    expect(page()).toContain(words);
  });

  it('grew while reading statements: "The bank has more to load"', async () => {
    await show(goingLoad({ grew: true, doing: 'statement' }));
    expect(page()).toContain('The bank has more to load');
    expect(page()).not.toContain('Waiting for the bank');
    expect(page()).not.toContain('business account');
  });

  it('grew and then reading balances keeps the balances words', async () => {
    await show(goingLoad({ grew: true, doing: 'balances' }));
    expect(page()).toContain('Reading the balances');
    expect(page()).not.toContain('The bank has more to load');
  });

  it('1 minute left is singular', async () => {
    await show(goingLoad({ minutes_left: 1 }));
    expect(page()).toContain('about 1 minute left');
    expect(page()).not.toContain('1 minutes');
  });

  it('2 minutes left is plural', async () => {
    await show(goingLoad({ minutes_left: 2 }));
    expect(page()).toContain('about 2 minutes left');
  });
});

describe('BankLoad: a done run', () => {
  it.each([
    [6, 'Bank loaded just now, 6 new transactions'],
    [1, 'Bank loaded just now, 1 new transaction'],
    [0, 'Bank loaded just now, no new transactions'],
  ])('ended just now with %i added', async (added, words) => {
    await show(doneLoad(at(10, 11, 59), { result: { added, changed: 0, balances_ok: true, differences: 0 } }));
    expect(page()).toContain(words);
    if (added === 1) expect(page()).not.toContain('1 new transactions');
    expect(button('Load now')).toBeEnabled();
  });

  it('on the phone, with nothing else to say: "Loaded just now, 6 new"', async () => {
    stubMedia(true);
    await show(doneLoad(at(10, 11, 59)));
    expect(page()).toContain('Loaded just now, 6 new');
    expect(page()).not.toContain('Bank loaded');
    expect(page()).not.toContain('transactions');
  });

  it.each([[1, 'Loaded just now, 1 new'], [0, 'Loaded just now, no new']])('on the phone, %i new', async (added, words) => {
    stubMedia(true);
    await show(doneLoad(at(10, 11, 59), { result: { added, changed: 0, balances_ok: true, differences: 0 } }));
    expect(page()).toContain(words);
    expect(page()).not.toContain('transaction');
  });

  it('on the phone, with a held row, the long words stay', async () => {
    stubMedia(true);
    await show(doneLoad(at(10, 11, 59), { held: [held('other')] }));
    expect(page()).toContain('Bank loaded just now, 6 new transactions');
  });

  it('an open page stops saying "just now"', async () => {
    await show(doneLoad(at(10, 11, 59)));
    expect(page()).toContain('just now');
    await pass(6 * 60_000);
    expect(page()).toContain('Bank loaded today, 11:59');
  });

  it('a page left open over midnight stops saying "today"', async () => {
    await show(REST);
    expect(page()).toContain('Bank loaded today, 07:03');
    await pass(12 * 3_600_000 + 60_000);
    expect(page()).toContain('Bank loaded yesterday, 07:03');
  });

  it('on the phone, with balances not updated, the long words stay', async () => {
    stubMedia(true);
    await show(doneLoad(at(10, 11, 59), { result: { added: 6, changed: 0, balances_ok: false, differences: 0 } }));
    expect(page()).toContain('Bank loaded just now, 6 new transactions');
    expect(page()).toContain('Balances were not updated');
  });

  it('ended 4:59 ago is still "just now"', async () => {
    await show(doneLoad(at(10, 11, 55, 1)));
    expect(page()).toContain('Bank loaded just now, 6 new transactions');
  });

  it('ended 5:00 ago shows the time, not the count', async () => {
    await show(doneLoad(at(10, 11, 55, 0)));
    expect(page()).toContain('Bank loaded today, 11:55');
    expect(page()).not.toMatch(/just now|new transaction/);
  });

  it.each([
    ['today, just after midnight', at(10, 0, 1), 'Bank loaded today, 00:01'],
    ['yesterday, just before midnight', at(9, 23, 58), 'Bank loaded yesterday, 23:58'],
    ['two days ago, less than 48 hours', at(8, 23, 59), 'Bank loaded 8 Jan, 23:59'],
  ])('%s', async (_name, ended, words) => {
    vi.setSystemTime(new Date(2030, 0, 10, 0, 10, 0));
    await show(doneLoad(ended));
    expect(page()).toContain(words);
    expect(button('Load now')).toBeEnabled();
  });

  it('balances_ok false: "Balances were not updated"', async () => {
    await show(doneLoad(at(10, 7, 3), { result: { added: 6, changed: 0, balances_ok: false, differences: 0 } }));
    expect(page()).toContain('Bank loaded today, 07:03');
    expect(page()).toContain('Balances were not updated');
  });

  it('balances_ok null says nothing about balances', async () => {
    await show(doneLoad(at(10, 7, 3), { result: { added: 6, changed: 0, balances_ok: null, differences: 0 } }));
    expect(page()).toContain('Bank loaded today, 07:03');
    expect(page()).not.toContain('Balances were not updated');
  });

  it('balances_ok true says nothing about balances', async () => {
    await show(REST);
    expect(page()).toContain('Bank loaded today, 07:03');
    expect(page()).not.toContain('Balances');
  });
});

const held = (reason: string, over: Partial<Load['held'][number]> = {}) =>
  ({ id: 't-1', description: 'Transfer to a card', day: '2030-01-09', amount: '250.00', currency: 'UAH', account: 'Blue card', reason, ...over });

describe('BankLoad: held rows', () => {
  it('one row: "1 transaction is not loaded" and its line, with the two buttons of a transfer', async () => {
    await show(doneLoad(at(10, 7, 3), { held: [held('no_second_side')] }));
    expect(page()).toContain('1 transaction is not loaded');
    expect(page()).toContain('250.00 ₴ on 9 Jan, Blue card');
    expect(page()).toContain('A transfer with no second side');
    expect(anyButton().map((b) => b.textContent)).toEqual(["It's spending", "Don't count", 'Load now']);
  });

  it('two rows: "2 transactions are not loaded" and a line for each', async () => {
    const second = held('not_in_a_month', { day: '2030-01-08', amount: '1200.00' });
    await show(doneLoad(at(10, 7, 3), { held: [held('no_second_side'), second] }));
    expect(page()).toContain('2 transactions are not loaded');
    expect(page()).toContain('250.00 ₴ on 9 Jan, Blue card');
    expect(page()).toContain('1 200.00 ₴ on 8 Jan, Blue card');
    expect(page()).toContain('Its day is outside every month');
  });

  it('a row in dollars is shown in dollars', async () => {
    await show(doneLoad(at(10, 7, 3), { held: [held('other', { currency: 'USD', amount: '20.00' })] }));
    expect(page()).toContain('$20.00 on 9 Jan, Blue card');
  });

  it.each([
    ['no_second_side', 'A transfer with no second side'],
    ['waits_for_rows', "A transfer, waiting for new rows on the other person's card"],
    ['second_side_late', 'Its second side came after it was counted as spending'],
    ['sides_differ', 'Its two sides do not match'],
    ['not_in_a_month', 'Its day is outside every month'],
    ['debt_over', 'It pays back more than is owed'],
    ['other', 'MoneyFlow could not place it'],
    ['a_new_reason', 'MoneyFlow could not place it'],
  ])('reason %s reads "%s"', async (reason, words) => {
    await show(doneLoad(at(10, 7, 3), { held: [held(reason)] }));
    expect(page()).toContain(words);
  });

  it('are listed under a failed run too', async () => {
    await show(failedLoad('bank_down', { held: [held('sides_differ')] }));
    expect(page()).toContain('The bank did not answer');
    expect(page()).toContain('1 transaction is not loaded');
    expect(page()).toContain('250.00 ₴ on 9 Jan, Blue card');
    expect(page()).toContain('Its two sides do not match');
  });
});

describe('BankLoad: a failed run', () => {
  it.each([
    ['bank_down', 'The bank did not answer'],
    ['row_refused', 'MoneyFlow could not save the new transactions'],
    ['stopped', 'The load stopped halfway'],
    ['not_started', 'The load could not be started'],
    ['database', 'The database did not answer'],
    ['other', 'Something went wrong'],
    ['a_new_code', 'Something went wrong'],
  ])('code %s reads "%s"', async (code, words) => {
    await show(failedLoad(code));
    expect(page()).toContain(words);
    expect(page()).toContain('Last good load: today, 07:03');
    expect(button('Try again')).toBeEnabled();
    expect(button('Load now')).toBeNull();
  });

  it.each(['token_refused', 'bank_down', 'row_refused', 'not_started'])('%s comes before anything is saved, so the data has not changed', async (code) => {
    await show(failedLoad(code));
    expect(page()).toContain('Your data has not changed.');
  });

  it.each(['stopped', 'database', 'other', 'a_new_code'])('%s can come after the rows are saved, so nothing is said about the data', async (code) => {
    await show(failedLoad(code));
    expect(page()).toContain('Last good load: today, 07:03');
    expect(page()).not.toContain('Your data');
  });

  it('a refused key names the person', async () => {
    await show(failedLoad('token_refused', { error: { code: 'token_refused', person: 'Kate' } }));
    expect(page()).toContain('The bank did not accept the key of Kate');
  });

  it('a refused key with no name', async () => {
    await show(failedLoad('token_refused', { error: { code: 'token_refused', person: null } }));
    expect(page()).toContain('The bank did not accept the key');
    expect(page()).not.toMatch(/key of/);
  });

  it('with no last good load says only that the data has not changed', async () => {
    await show(failedLoad('bank_down', { last_ok_at: null }));
    expect(page()).toContain('Your data has not changed');
    expect(page()).not.toContain('Last good load');
  });
});

describe('BankLoad: never loaded, and a place that cannot load', () => {
  it('never: the words and the button', async () => {
    await show({ ...NO_BANK, can_load: true });
    expect(page()).toContain('The bank has not been loaded yet');
    expect(button('Load now')).toBeEnabled();
  });

  it('never and can_load false: it asks and shows no card', async () => {
    const view = await show(NO_BANK);
    expect(gets()).toBe(1);
    expect(view.container).toBeEmptyDOMElement();
  });

  it('done and can_load false: the time, no button', async () => {
    await show({ ...REST, can_load: false });
    expect(page()).toContain('Bank loaded today, 07:03');
    expect(anyButton()).toHaveLength(0);
  });

  it('failed and can_load false: the words, no button', async () => {
    await show(failedLoad('bank_down', { can_load: false }));
    expect(page()).toContain('The bank did not answer');
    expect(anyButton()).toHaveLength(0);
  });
});

describe('BankLoad: a failed GET', () => {
  it('shows no card', async () => {
    get = () => json({ detail: 'boom' }, 500);
    const view = await show();
    expect(gets()).toBe(1);
    expect(view.container).toBeEmptyDOMElement();
  });

  it('after an answer keeps that answer', async () => {
    await show(REST);
    get = () => json({ detail: 'boom' }, 500);
    await comeBack();
    expect(gets()).toBe(2);
    expect(page()).toContain('Bank loaded today, 07:03');
  });
});

describe('BankLoad: when it asks', () => {
  it('asks again when the page gets the focus back', async () => {
    await show(REST);
    get = answers(goingLoad());
    await comeBack();
    expect(page()).toContain('Step 3 of 6');
    expect(gets()).toBe(2);
  });

  it('does not poll after a done run', async () => {
    await show(REST);
    await pass(30_000);
    expect(page()).toContain('Bank loaded today, 07:03');
    expect(gets()).toBe(1);
  });

  it.each([
    ['going', goingLoad()],
    ['starting', goingLoad({ step: null, steps: null, share: 0, doing: null, minutes_left: null }, { state: 'starting' })],
  ])('polls every 3 seconds while %s', async (_name, load) => {
    await show(load);
    expect(gets()).toBe(1);
    await pass(2_900);
    expect(gets()).toBe(1);
    await pass(200);
    expect(gets()).toBe(2);
    await pass(3_100);
    expect(gets()).toBe(3);
  });

  it('stops polling when the run ends', async () => {
    await show(goingLoad());
    get = answers(doneLoad(at(10, 12, 0), { run: 'r-2' }));
    await pass(3_100);
    expect(page()).toContain('Bank loaded just now');
    const asked = gets();
    await pass(30_000);
    expect(gets()).toBe(asked);
  });

  it('does not poll while the page is hidden, and goes on when it is back', async () => {
    await show(goingLoad());
    expect(page()).toContain('Step 3 of 6');
    await see('hidden');
    const asked = gets();
    await pass(30_000);
    expect(gets()).toBe(asked);
    await see('visible');
    expect(gets()).toBe(asked + 1);
    await pass(3_100);
    expect(gets()).toBe(asked + 2);
  });
});

describe('BankLoad: a new ended run refreshes the other queries', () => {
  let probe: ReturnType<typeof vi.fn<() => Promise<number>>>;

  function Probe() {
    useQuery({ queryKey: ['probe'], queryFn: probe, staleTime: Infinity });
    return null;
  }

  function app() {
    probe = vi.fn(() => Promise.resolve(1));
    const client = newClient();
    client.setQueryData(['other'], 1); // on no screen: it must be marked stale too
    render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);
    return client;
  }
  const stale = (client: QueryClient) => client.getQueryState(['other'])?.isInvalidated;
  const NEXT = doneLoad(at(10, 11, 59), { run: 'r-9' });

  it('the first answer refreshes nothing', async () => {
    const client = app();
    get = answers(REST);
    mount(client);
    await settle();
    expect(page()).toContain('Bank loaded today, 07:03');
    expect(probe).toHaveBeenCalledTimes(1);
    expect(stale(client)).toBe(false);
  });

  it.each([
    ['done', NEXT],
    ['failed', failedLoad('bank_down', { run: 'r-9' })],
  ])('a new %s run refreshes once, and bank-load is not asked again for it', async (_name, next) => {
    const client = app();
    get = answers(REST);
    mount(client);
    await settle();
    get = answers(next);
    await comeBack();
    expect(probe).toHaveBeenCalledTimes(2);
    expect(stale(client)).toBe(true);
    expect(gets()).toBe(2);
    await comeBack();
    expect(probe).toHaveBeenCalledTimes(2);
  });

  it('a run seen going and then done refreshes once', async () => {
    const client = app();
    get = answers(goingLoad());
    mount(client);
    await settle();
    await pass(3_100);
    expect(probe).toHaveBeenCalledTimes(1);
    get = answers(doneLoad(at(10, 12, 0), { run: 'r-2' }));
    await pass(3_100);
    expect(probe).toHaveBeenCalledTimes(2);
    await pass(30_000);
    expect(probe).toHaveBeenCalledTimes(2);
  });

  it('the first run after "never" refreshes', async () => {
    const client = app();
    get = answers({ ...NO_BANK, can_load: true });
    mount(client);
    await settle();
    get = answers(NEXT);
    await comeBack();
    expect(probe).toHaveBeenCalledTimes(2);
  });

  it('a move to the other screen does not lose the shown run', async () => {
    const client = app();
    get = answers(REST);
    const first = mount(client);
    await settle();
    first.unmount();
    get = answers(NEXT); // ended while no card was on screen
    const second = mount(client);
    await settle();
    expect(page()).toContain('Bank loaded just now');
    expect(probe).toHaveBeenCalledTimes(2);
    second.unmount();
    mount(client);
    await settle();
    expect(probe).toHaveBeenCalledTimes(2);
  });

  it('nor does an hour on another page', async () => {
    const client = app();
    get = answers(REST);
    const first = mount(client);
    await settle();
    first.unmount();
    await pass(3_600_000);
    get = answers(NEXT);
    mount(client);
    await settle();
    expect(probe).toHaveBeenCalledTimes(2);
  });
});

describe('BankLoad: the button', () => {
  const started = goingLoad({ step: 0 }, { by: 'button' });

  it('202: one POST, the running load, no toast', async () => {
    await show(REST);
    post = answers(started, 202);
    get = answers(started);
    await press();
    expect(posts()).toHaveLength(1);
    expect(posts()[0]?.url).toBe('/api/bank-load');
    expect(posts()[0]?.headers['x-requested-with']).toBe('XMLHttpRequest');
    expect(page()).toContain('Step 1 of 6');
    expect(anyButton()).toHaveLength(0);
    expect(page()).not.toContain('already going');
  });

  it('"Try again" sends the POST too', async () => {
    await show(failedLoad('bank_down'));
    post = answers(started, 202);
    get = answers(started);
    await press('Try again');
    expect(posts()).toHaveLength(1);
    expect(page()).toContain('Step 1 of 6');
  });

  it.each([
    ['schedule' as const, 'A load is already going, the schedule started it at 07:00'],
    ['button' as const, 'A load is already going, it was started by hand at 07:00'],
  ])('409 with a body, started by %s: the running load and a toast with no button', async (by, words) => {
    await show(REST);
    const running = goingLoad({}, { by });
    post = answers(running, 409);
    get = answers(running);
    await press();
    expect(page()).toContain('Step 3 of 6');
    const toast = document.querySelector('.toast');
    expect(toast).toHaveAttribute('role', 'status');
    expect(toast?.textContent).toBe(words);
    expect(anyButton()).toHaveLength(0);
  });

  it('409 of a copy: its words as an alert, the button stays', async () => {
    await show(REST);
    post = () => json({ detail: 'This is a copy, changes are off' }, 409);
    await press();
    expect(screen.getByRole('alert')).toHaveTextContent('This is a copy, changes are off');
    expect(button('Load now')).toBeEnabled();
    expect(screen.queryByRole('progressbar')).toBeNull();
    expect(page()).not.toContain('already going');
  });

  it('503 with a going run: the running load, no alert, no toast', async () => {
    await show(REST);
    post = answers(started, 503);
    get = answers(started);
    await press();
    expect(page()).toContain('Step 1 of 6');
    expect(screen.queryByRole('alert')).toBeNull();
    expect(page()).not.toContain('already going');
  });

  it('503 with a failed run: "The load could not be started" and "Try again"', async () => {
    await show(REST);
    const failed = failedLoad('not_started');
    post = answers(failed, 503);
    get = answers(failed);
    await press();
    expect(page()).toContain('The load could not be started');
    expect(button('Try again')).toBeEnabled();
  });

  it('no network: words as an alert, the button stays and works again', async () => {
    await show(REST);
    post = () => Promise.reject(new TypeError('Failed to fetch'));
    await press();
    expect(screen.getByRole('alert')).toHaveTextContent('The load could not be started');
    expect(button('Load now')).toBeEnabled();
    await press();
    expect(posts()).toHaveLength(2);
  });

  it('a lost answer to a load that did start: the running load, and no error when it has ended', async () => {
    await show(REST);
    post = () => Promise.reject(new TypeError('Failed to fetch'));
    get = answers(goingLoad());
    await press();
    expect(page()).toContain('Step 3 of 6');
    expect(screen.queryByRole('alert')).toBeNull();
    get = answers(doneLoad(at(10, 12, 0), { run: 'r-2' }));
    await pass(3000);
    await settle();
    expect(page()).toContain('Bank loaded just now');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('an old GET answer that lands after the POST does not bring the old state back', async () => {
    await show(REST);
    let land: (answer: Response) => void = () => undefined;
    get = () => new Promise<Response>((resolve) => { land = resolve; });
    await comeBack();
    post = answers(started, 202);
    await press();
    expect(page()).toContain('Step 1 of 6');
    land(json(REST));
    await settle();
    expect(page()).toContain('Step 1 of 6');
  });

  it('offline: fails at once and is not sent later', async () => {
    await show(REST);
    post = () => Promise.reject(new TypeError('Failed to fetch'));
    onlineManager.setOnline(false);
    try {
      await press();
      expect(screen.getByRole('alert')).toHaveTextContent('The load could not be started');
      expect(posts()).toHaveLength(1);
    } finally {
      onlineManager.setOnline(true);
    }
    await settle();
    expect(posts()).toHaveLength(1);
  });

  it('a lost answer, and the page comes back when the run has ended: no error', async () => {
    await show(REST);
    post = () => Promise.reject(new TypeError('Failed to fetch'));
    get = () => json({ detail: 'boom' }, 500);
    await press();
    expect(screen.getByRole('alert')).toHaveTextContent('The load could not be started');
    get = answers(doneLoad(at(10, 11, 59), { run: 'r-2' }));
    await comeBack();
    expect(page()).toContain('Bank loaded just now');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('a press on one screen keeps the button off on the other', async () => {
    const client = newClient();
    get = answers(REST);
    const first = mount(client);
    await settle();
    post = () => new Promise<Response>(() => undefined);
    await press();
    first.unmount();
    mount(client);
    await settle();
    expect(screen.getByRole('button', { name: 'Load now' })).toBeDisabled();
  });

  it('two quick presses send one POST, and the button is off meanwhile', async () => {
    await show(REST);
    post = () => new Promise<Response>(() => undefined);
    const load = screen.getByRole('button', { name: 'Load now' });
    fireEvent.click(load);
    await pass(1); // one tick: the button has re-rendered
    fireEvent.click(load);
    await settle();
    expect(posts()).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Load now' })).toBeDisabled();
  });
});
