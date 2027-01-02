import '@testing-library/jest-dom/vitest';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import type { BankLoad } from './api';
import accounts from './mocks/accounts.json';
import cashEdits from './mocks/cash-edits.json';
import categories from './mocks/categories.json';
import cycle from './mocks/cycle.json';
import meta from './mocks/meta.json';
import months from './mocks/months.json';
import plan from './mocks/plan.json';
import transactions from './mocks/transactions.json';
import transfers from './mocks/transfers.json';
import { resetSignIn } from './signIn';
import { NO_BANK, at, doneLoad, goingLoad } from './test/bankLoad';
import { effectOf, json, salaryOf, stubMedia, waiting } from './test/salary';
import { pickOption } from './test/select';

// How long loaded data is good for, and which edits end that early.

const DATA: Record<string, unknown> = {
  '/api/accounts': accounts,
  '/api/cash-edits': cashEdits,
  '/api/categories': categories,
  '/api/cycle': cycle,
  '/api/meta': meta,
  '/api/months': months,
  '/api/plan': plan,
  '/api/transactions': transactions,
  '/api/transfers': transfers,
};

/** Every request the app sent, in order. */
let sent: { method: string; path: string }[] = [];
let bankNow: BankLoad = NO_BANK;
let salaryWaits = false;

/** GETs to leave unanswered: the next one of each path waits for its release. */
const held = new Map<string, Promise<void>>();

/** The next GET of this path is answered only when the returned function is called, with the data of when it was sent. */
function hold(path: string): () => Promise<void> {
  let release = () => {};
  held.set(path, new Promise<void>((done) => (release = done)));
  return async () => {
    release();
    await settle();
  };
}

function answer(method: string, path: string): Response {
  if (path === '/api/bank-load') return json(bankNow);
  if (path.startsWith('/api/bank-load/held/')) {
    bankNow = { ...bankNow, held: [] };
    return json(bankNow);
  }
  const salary = /^\/api\/salaries\/[^/]+(\/preview|\/month)?$/.exec(path);
  if (salary) {
    if (salary[1] === '/preview') return json(effectOf('2099-02', '2099-01-29'));
    if (method === 'PUT') {
      salaryWaits = false;
      return json(effectOf('2099-02', '2099-01-29'));
    }
    return json(salaryOf());
  }
  if (method === 'GET') {
    if (path === '/api/meta') return json({ ...meta, waiting_salaries: salaryWaits ? [waiting()] : [] });
    if (path.endsWith('/history')) return json([]);
    return path in DATA ? json(DATA[path]) : json({ detail: 'not stubbed: ' + path }, 500);
  }
  if (path === '/api/cash-edits') return json(cashEdits[0]);
  return json({ updated: 1 });
}

beforeEach(() => {
  resetSignIn();
  localStorage.clear();
  sent = [];
  held.clear();
  bankNow = NO_BANK;
  salaryWaits = false;
  stubMedia(false);
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = decodeURIComponent(new URL(String(input), 'http://app.test').pathname);
      const method = init?.method ?? 'GET';
      sent.push({ method, path });
      const response = answer(method, path);
      const wait = method === 'GET' ? held.get(path) : undefined;
      if (wait) {
        held.delete(path);
        await wait;
      }
      return response;
    }),
  );
});

afterEach(() => {
  cleanup(); // first: a page that is still mounted would ask again
  resetSignIn();
  localStorage.clear();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const gets = (path: string, from = 0) => sent.slice(from).filter((c) => c.method === 'GET' && c.path === path).length;
const writes = () => sent.filter((c) => c.method !== 'GET').map((c) => c.method + ' ' + c.path);

/** Lets the answered requests reach the page. */
const settle = () => act(() => new Promise<void>((done) => setTimeout(done, 30)));

/** Moves the clock the cache reads; timers stay real. */
function later(ms: number) {
  const real = Date.now.bind(Date);
  vi.spyOn(Date, 'now').mockImplementation(() => real() + ms);
}

async function focus() {
  act(() => void window.dispatchEvent(new Event('visibilitychange')));
  await settle();
}

type Page = 'This cycle' | 'Months' | 'Transactions' | 'Plan' | 'Categories' | 'Accounts';
type User = ReturnType<typeof userEvent.setup>;

async function open(path = '/'): Promise<User> {
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  await settle();
  return user;
}

async function go(user: User, ...pages: Page[]) {
  for (const page of pages) {
    const nav = screen.getByRole('navigation', { name: 'Main' });
    await user.click(within(nav).getByRole('link', { name: new RegExp('^' + page) }));
    await settle();
  }
}

/** The shell loads these on every page, so an edit must bring them again before any page change. */
const SHELL = ['/api/meta', '/api/accounts'];

const notAskedSinceWrite = (paths: string[]) => {
  const last = sent.map((c) => c.method !== 'GET').lastIndexOf(true);
  return paths.filter((p) => gets(p, last + 1) === 0);
};

/** Called right after the edit; the function it returns is called after the page changes. */
function watchWrite(paths: string[]) {
  const shellMissing = notAskedSinceWrite(paths.filter((p) => SHELL.includes(p)));
  return () => {
    const missing = [...shellMissing, ...notAskedSinceWrite(paths.filter((p) => !SHELL.includes(p)))];
    expect(missing, 'not asked for again after the write').toEqual([]);
  };
}

const expectCached = (paths: string[]) =>
  expect(paths.filter((p) => gets(p) === 0), 'loaded before the write').toEqual([]);

const press = (user: User, name: string | RegExp, within_: HTMLElement = document.body) =>
  within(within_).findByRole('button', { name }).then((b) => user.click(b));

const HISTORY = '/api/transactions/tx-2/history';

async function openEditor(user: User): Promise<HTMLElement> {
  const row = (await screen.findByText('Sample groceries')).closest('tr') as HTMLElement;
  await press(user, 'Edit category', row);
  const dialog = await screen.findByRole('dialog', { name: 'Change category' });
  await settle();
  return dialog;
}

async function changeCategory(user: User) {
  const editor = await openEditor(user);
  await pickOption(user, within(editor).getByRole('combobox', { name: 'Category' }), 'Fun');
  await press(user, 'Save', editor);
  await screen.findByText('Category saved');
  await settle();
}

describe('data younger than 60 seconds is not loaded again', () => {
  it('focus inside 60 s sends no GET', async () => {
    await open('/');
    const before = sent.length;
    expect(before).toBeGreaterThan(0);
    later(30_000);
    await focus();
    expect(sent.slice(before)).toEqual([]);
  });

  it('focus after 60 s asks for meta, cycle and accounts again', async () => {
    await open('/');
    const before = sent.length;
    later(61_000);
    await focus();
    expect(['/api/meta', '/api/cycle', '/api/accounts'].filter((p) => gets(p, before) === 0)).toEqual([]);
  });

  it.each([
    ['inside', 0, 1],
    ['after', 61_000, 2],
  ])('This cycle, Months, This cycle %s 60 s', async (_when, wait, times) => {
    const user = await open('/');
    await go(user, 'Months');
    if (wait) later(wait);
    await go(user, 'This cycle');
    expect(gets('/api/cycle')).toBe(times);
  });

  it('a running bank load is still asked for every 3 s', async () => {
    vi.useFakeTimers();
    bankNow = goingLoad();
    render(
      <MemoryRouter initialEntries={['/accounts']}>
        <App />
      </MemoryRouter>,
    );
    const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
    await pass(100);
    expect(gets('/api/bank-load')).toBe(1);
    await pass(3000);
    expect(gets('/api/bank-load')).toBe(2);
    await pass(3000);
    expect(gets('/api/bank-load')).toBe(3);
  });
});

interface Edit {
  name: string;
  /** Pages opened first, so their data is cached. */
  cache: Page[];
  /** The page the edit is made on. */
  on: Page;
  edit: (user: User) => Promise<void>;
  write: string;
  /** Pages opened after the edit. */
  then: Page[];
  asks: string[];
  before?: () => void;
}

async function renameTo(user: User, old: string) {
  await press(user, 'Rename ' + old);
  const field = screen.getByRole('textbox', { name: 'New name of ' + old });
  await user.clear(field);
  await user.type(field, 'Renamed');
  await press(user, 'Save');
}

const NAMED = ['/api/transactions', '/api/cycle', '/api/months', '/api/plan', '/api/cash-edits'];
const NAMED_PAGES: Page[] = ['Transactions', 'This cycle', 'Months', 'Plan', 'Accounts'];

const expandFood = async (user: User) => {
  const grid = await screen.findByRole('region', { name: 'Plan ahead' });
  await press(user, /Food/, grid);
  return grid;
};

const EDITS: Edit[] = [
  {
    name: 'a. a new category for a transaction',
    cache: ['Accounts', 'Categories'],
    on: 'Transactions',
    edit: changeCategory,
    write: 'PUT /api/transactions/tx-2/category',
    then: ['Categories', 'Accounts', 'Transactions'],
    asks: ['/api/meta', '/api/categories', '/api/transfers', HISTORY],
  },
  {
    name: 'c. "Don\'t count" a transaction',
    cache: ['Accounts', 'Categories'],
    on: 'Transactions',
    edit: async (user) => {
      const editor = await openEditor(user);
      await press(user, "Don't count", editor);
      await user.type(screen.getByRole('textbox', { name: 'Reason' }), 'paid for a friend');
      await press(user, 'Save', screen.getByRole('dialog'));
    },
    write: 'PUT /api/transactions/tx-2/not-counted',
    then: ['Categories', 'Accounts'],
    asks: ['/api/meta', '/api/categories', '/api/transfers'],
  },
  {
    name: 'd. a plan amount in a cell',
    cache: ['Categories'],
    on: 'Plan',
    edit: async (user) => {
      const grid = await expandFood(user);
      await press(user, /^Edit Groceries, 2099-03/, grid);
      const amount = screen.getByRole('textbox', { name: /^Amount for / });
      await user.clear(amount);
      await user.type(amount, '4321');
      await press(user, 'Save', screen.getByRole('dialog'));
    },
    write: 'PUT /api/plan',
    then: ['Categories'],
    asks: ['/api/categories'],
  },
  {
    name: 'e. a new plan line',
    cache: ['Categories'],
    on: 'Plan',
    edit: async (user) => {
      const grid = await screen.findByRole('region', { name: 'Plan ahead' });
      await press(user, 'Add a plan line', grid);
      await settle();
      await pickOption(user, within(grid).getByRole('combobox', { name: 'Category' }), 'Fun');
      await user.type(within(grid).getByRole('textbox', { name: 'Amount' }), '100');
      await press(user, 'Save', grid);
    },
    write: 'PUT /api/plan',
    then: ['Categories'],
    asks: ['/api/categories'],
  },
  {
    name: 'f. a renamed category',
    cache: NAMED_PAGES,
    on: 'Categories',
    edit: (user) => renameTo(user, 'Fun'),
    write: 'PATCH /api/categories/Fun',
    then: NAMED_PAGES,
    asks: NAMED,
  },
  {
    name: 'g. a renamed subcategory',
    cache: NAMED_PAGES,
    on: 'Categories',
    edit: (user) => renameTo(user, 'Groceries'),
    write: 'PATCH /api/categories/Food/subcategories/Groceries',
    then: NAMED_PAGES,
    asks: NAMED,
  },
  {
    name: 'h. cash spending',
    cache: ['Categories'],
    on: 'Accounts',
    edit: async (user) => {
      await press(user, 'Edit cash in hand');
      const amount = screen.getByRole('textbox', { name: 'I have now, UAH' });
      await user.clear(amount);
      await user.type(amount, '1000');
      await user.click(screen.getByRole('radio', { name: 'Spending' }));
      const form = amount.closest('form') as HTMLElement;
      await pickOption(user, within(form).getByRole('combobox', { name: 'Category' }), 'Food');
      await press(user, 'Save', form);
    },
    write: 'POST /api/cash-edits',
    then: ['Categories'],
    asks: ['/api/categories'],
  },
  {
    name: 'i. a transfer',
    cache: ['Categories'],
    on: 'Accounts',
    edit: async (user) => {
      await pickOption(user, await screen.findByRole('combobox', { name: 'Person' }), 'Alex');
      await user.type(screen.getByLabelText(/^Amount/), '123');
      await press(user, 'Record transfer');
    },
    write: 'POST /api/transfers',
    then: ['Categories'],
    asks: ['/api/categories'],
  },
  {
    name: 'j. the month of a waiting salary',
    before: () => {
      salaryWaits = true;
    },
    cache: ['Categories', 'Accounts'],
    on: 'This cycle',
    edit: async (user) => {
      await press(user, 'Choose month');
      const dialog = await screen.findByRole('dialog');
      const save = await within(dialog).findByRole('button', { name: 'Save' });
      await waitFor(() => expect(save).toBeEnabled());
      await user.click(save);
    },
    write: 'PUT /api/salaries/s1/month',
    then: ['Categories', 'Accounts'],
    asks: ['/api/categories', '/api/transfers', '/api/cash-edits'],
  },
  {
    name: 'k. a held bank row answered as spending (guard)',
    before: () => {
      bankNow = doneLoad(at(10, 7, 3), {
        held: [{ id: 'h1', description: 'Sample held', day: '2099-01-04', amount: '50.00', currency: 'UAH', account: 'Main card', reason: 'no_second_side', comment: '' }],
      });
    },
    cache: ['Months', 'Plan', 'Categories'],
    on: 'Accounts',
    edit: async (user) => {
      await press(user, "It's spending");
      await settle();
      const dialog = screen.getByRole('dialog');
      await pickOption(user, within(dialog).getByRole('combobox', { name: 'Category' }), 'Food');
      await press(user, 'Save', dialog);
    },
    write: 'POST /api/bank-load/held/h1/spending',
    then: ['Months', 'Plan', 'Categories'],
    asks: ['/api/months', '/api/plan', '/api/categories'],
  },
  {
    name: 'm1. the due day of a plan line (guard)',
    cache: ['This cycle'],
    on: 'Plan',
    edit: async (user) => {
      const grid = await expandFood(user);
      await press(user, /^Due day for Groceries/, grid);
      const popover = screen.getByRole('dialog');
      await pickOption(user, within(popover).getByRole('combobox', { name: 'Day' }), '7');
      await press(user, 'Save', popover);
    },
    write: 'PUT /api/plan/due-day',
    then: ['This cycle', 'Plan'],
    asks: ['/api/cycle', '/api/plan'],
  },
  {
    name: 'm2. a closed line (guard)',
    cache: ['Plan'],
    on: 'This cycle',
    edit: async (user) => {
      await user.click((await screen.findAllByRole('button', { name: 'Close Rent' }))[0] as HTMLElement);
    },
    write: 'PUT /api/plan/closed',
    then: ['Plan', 'This cycle'],
    asks: ['/api/plan', '/api/cycle'],
  },
];

describe('after an edit, a page opened inside 60 s loads again', () => {
  it.each(EDITS)('$name', async ({ before, cache, on, edit, write, then, asks }) => {
    before?.();
    const user = await open('/');
    await go(user, ...cache, on);
    await edit(user);
    await settle();
    expect(writes()).toContain(write);
    // history is loaded by the editor itself, so it is cached by the edit
    expectCached(asks);
    const check = watchWrite(asks);
    await go(user, ...then);
    if (asks.includes(HISTORY)) await openEditor(user);
    check();
  });

  it('b. Undo in the toast', async () => {
    const paths = ['/api/meta', '/api/categories', '/api/transfers', HISTORY];
    const user = await open('/');
    await go(user, 'Accounts', 'Categories', 'Transactions');
    await changeCategory(user);
    // the editor again, so categories and history are cached anew. Transfers can't be: leaving the page drops the toast.
    await press(user, 'Cancel', await openEditor(user));
    expectCached(paths);
    const toast = screen.getByText('Category saved').closest('[role="status"]') as HTMLElement;
    await press(user, 'Undo', toast);
    await settle();
    expect(writes()).toContain('DELETE /api/transactions/tx-2/category');
    const check = watchWrite(paths);
    await go(user, 'Categories', 'Accounts', 'Transactions');
    await openEditor(user);
    check();
  });

  // The same undo function with no save before it, so nothing else can have made transfers stale.
  it('b2. Undo of a row that is not counted', async () => {
    const paths = ['/api/meta', '/api/categories', '/api/transfers'];
    const user = await open('/');
    await go(user, 'Accounts', 'Categories', 'Transactions');
    expectCached(paths);
    const table = await screen.findByRole('region', { name: 'Not counted table' });
    await press(user, 'Undo', table);
    await settle();
    expect(writes()).toContain('DELETE /api/transactions/Sample skipped/not-counted');
    const check = watchWrite(paths);
    await go(user, 'Categories', 'Accounts');
    check();
  });

  it('l. a bank load that ends (guard)', { timeout: 15_000 }, async () => {
    const pages = ['/api/months', '/api/plan', '/api/categories'];
    bankNow = goingLoad();
    const user = await open('/months');
    await go(user, 'Plan', 'Categories', 'Accounts');
    expectCached(pages);
    const ended = sent.length;
    bankNow = doneLoad(at(10, 7, 3), { run: 'r-2' });
    await screen.findByRole('button', { name: 'Load now' }, { timeout: 6000 });
    await go(user, 'Months', 'Plan', 'Categories');
    expect(pages.filter((p) => gets(p, ended) === 0)).toEqual([]);
  });
});

describe('a GET sent before a write and answered after it does not count as fresh', () => {
  const askedAfterWrite = (path: string) => expect(notAskedSinceWrite([path]), 'not asked for again after the write').toEqual([]);

  it('n1. of a page left behind', async () => {
    const release = hold('/api/months');
    const user = await open('/');
    await go(user, 'Months', 'Transactions');
    await changeCategory(user);
    expect(writes()).toContain('PUT /api/transactions/tx-2/category');
    await release();
    await go(user, 'Months');
    askedAfterWrite('/api/months');
  });

  it('n2. of a page on screen', async () => {
    const release = hold('/api/cash-edits');
    const user = await open('/accounts');
    await press(user, 'Edit cash in hand');
    const amount = screen.getByRole('textbox', { name: 'I have now, UAH' });
    await user.clear(amount);
    await user.type(amount, '1000');
    await user.click(screen.getByRole('radio', { name: 'Correction' }));
    await press(user, 'Save', amount.closest('form') as HTMLElement);
    await settle();
    expect(writes()).toContain('POST /api/cash-edits');
    await release();
    askedAfterWrite('/api/cash-edits');
  });

  it('n3. of a list whose edit names its keys', async () => {
    const release = hold('/api/months');
    const user = await open('/');
    await go(user, 'Months', 'This cycle');
    await user.click((await screen.findAllByRole('button', { name: 'Close Rent' }))[0] as HTMLElement);
    await settle();
    expect(writes()).toContain('PUT /api/plan/closed');
    await release();
    await go(user, 'Months');
    askedAfterWrite('/api/months');
  });

  it('n4. from before the end of a bank load', { timeout: 15_000 }, async () => {
    bankNow = goingLoad();
    const release = hold('/api/months');
    const user = await open('/months');
    await go(user, 'Accounts');
    const ended = sent.length;
    bankNow = doneLoad(at(10, 7, 3), { run: 'r-2' });
    await screen.findByRole('button', { name: 'Load now' }, { timeout: 6000 });
    await settle();
    await release();
    await go(user, 'Months');
    expect(gets('/api/months', ended), 'not asked for again after the load').toBeGreaterThan(0);
  });
});
