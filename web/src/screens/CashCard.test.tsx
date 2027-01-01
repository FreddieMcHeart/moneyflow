import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { noBank } from '../test/bankLoad';
import type { AccountRow, AccountsScreen as AccountsData, CashEdit } from '../api';
import { plain, setBaseCurrency, uahExact } from '../format';
import { listOptions } from '../test/select';
import { AccountsScreen } from './Accounts';
import { allStale } from '../test/allStale';

// MF-44/T2 (red). The number at the start of a name is the behaviour in the plan; "focus" is its review focus.

const NNBSP = String.fromCodePoint(0x202f);
const INVALID = 'Enter an amount of 0 or more, at most 2 decimals';
const SAME = 'The same as the app has';
const NOTE_SPENDING = "Counts as spending in this cycle's budget";
const NOTE_INCOME = "Counts as income in this cycle's budget";
const NOTE_CORRECTION = 'Changes cash and the total, not the budget';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const noContent = () => new Response(null, { status: 204 });

const CATEGORIES = {
  categories: [
    { category: 'Food', subcategories: [null, 'Bakery', 'Groceries'] },
    { category: 'Fun', subcategories: ['Cinema'] },
    { category: 'Income', subcategories: ['Salary'] },
    { category: 'Debts', subcategories: [] },
    { category: 'Investments', subcategories: [] },
    { category: 'Credit', subcategories: [] },
  ],
};

const edit = (id: string, over: Partial<CashEdit> = {}): CashEdit => ({
  id,
  date: '2026-12-23',
  kind: 'spending',
  difference: '-300.00',
  counted: '950.00',
  category: 'Food',
  subcategory: 'Groceries',
  created_at: '2026-12-23T10:00:00',
  ...over,
});

const EDITS: CashEdit[] = [
  edit('ce-1'),
  edit('ce-2', { kind: 'correction', date: '2026-12-12', difference: '40.00', category: null, subcategory: null }),
  edit('ce-3', { kind: 'income', difference: '150.00', category: null, subcategory: null }),
  edit('ce-4', { date: '2026-12-05', difference: '-20.00', category: 'Fun', subcategory: null }),
];

interface Call {
  url: string;
  method: string;
  body: unknown;
  auth: string | null;
}
type PostBody = { counted: string; expected: string; kind: CashEdit['kind']; category: string | null; subcategory: string | null };

interface Options {
  balance?: string | null;
  noCash?: boolean;
  edits?: CashEdit[];
  listFails?: boolean;
  // answers the n-th POST (from 0) instead of the default 201
  post?: (n: number, state: State) => Response | Promise<Response> | undefined;
  del?: () => Response;
}
interface State {
  balance: string | null;
  edits: CashEdit[];
}

const account = (id: string, name: string, kind: AccountRow['kind'], value: string | null): AccountRow => ({
  id,
  name,
  kind,
  owner: 'Alex',
  currency: 'UAH',
  balance: value,
  balance_uah: value,
  available: null,
  read_at: null,
  stale: false,
});

function stubApi(opts: Options = {}) {
  const calls: Call[] = [];
  const state: State = { balance: opts.balance === undefined ? '1250.00' : opts.balance, edits: [...(opts.edits ?? [])] };
  let posts = 0;
  const accounts = (): AccountsData => ({
    total: { amount: state.balance ?? '0', currency: 'UAH', rates: [], by_kind: [{ kind: 'cash', amount: state.balance ?? '0' }], left_out: [] },
    accounts: opts.noCash ? [] : [account('cash-1', 'Cash', 'cash', state.balance)],
  });
  const answer = async (url: string, method: string, body: unknown): Promise<Response> => {
    if (url.startsWith('/api/accounts')) return json(accounts());
    if (url.startsWith('/api/transfers')) return json([]);
    if (url.startsWith('/api/categories')) return json(CATEGORIES);
    if (url === '/api/cash-edits' && method === 'GET') return opts.listFails ? json({ detail: 'boom' }, 500) : json(state.edits);
    if (url === '/api/cash-edits' && method === 'POST') {
      const custom = opts.post?.(posts++, state);
      if (custom) return custom;
      const b = body as PostBody;
      const difference = ((Math.round(Number(b.counted) * 100) - Math.round(Number(b.expected) * 100)) / 100).toFixed(2);
      const made = edit('ce/new 1', { kind: b.kind, difference, counted: b.counted, category: b.category, subcategory: b.subcategory });
      state.balance = b.counted;
      state.edits = [made, ...state.edits];
      return json(made, 201);
    }
    if (url.startsWith('/api/cash-edits/') && method === 'DELETE') {
      if (opts.del) return opts.del();
      const id = decodeURIComponent(url.slice('/api/cash-edits/'.length));
      state.edits = state.edits.filter((e) => e.id !== id);
      return noContent();
    }
    throw new Error('unexpected ' + method + ' ' + url);
  };
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      const headers = (init?.headers ?? {}) as Record<string, string>;
      const body: unknown = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method, body, auth: headers.authorization ?? null });
      if (url === '/api/bank-load') return Promise.resolve(noBank());
      return answer(url, method, body);
    }),
  );
  return {
    calls,
    state,
    posts: () => calls.filter((c) => c.method === 'POST'),
    deletes: () => calls.filter((c) => c.method === 'DELETE'),
    gets: (path: string) => calls.filter((c) => c.method === 'GET' && c.url === path),
  };
}

function renderScreen() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/accounts']}>
        <AccountsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const invalidated = () => invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] } | undefined)?.queryKey?.[0]);
  return { invalidate, invalidated, allStale: () => allStale(invalidate) };
}

// Waits for an element and fails by assertion, not by a library error.
async function must<T extends Element = HTMLElement>(query: () => Element | null | undefined, what: string): Promise<T> {
  let found: Element | null | undefined;
  await waitFor(() => {
    found = query();
    expect(found ?? null, what).not.toBeNull();
  });
  return found as T;
}

const flat = (s: string | null | undefined) => (s ?? '').replace(/\s+/g, ' ').trim();
const card = () => screen.getByRole('region', { name: 'Cash' });
const cardText = () => flat(card().textContent);
const hasText = (s: string) => waitFor(() => expect(cardText()).toContain(flat(s)));
const button = (name: string) => within(card()).queryByRole('button', { name });
const pencil = () => button('Edit cash in hand');
const field = () => within(card()).queryByLabelText('I have now, UAH') as HTMLInputElement | null;
const radio = (name: string) => within(card()).queryByRole('radio', { name });
const radioNames = () => within(card()).queryAllByRole('radio').map((r) => flat((r as HTMLInputElement).labels?.[0]?.textContent));
const checked = () => within(card()).queryAllByRole('radio').filter((r) => (r as HTMLInputElement).checked);
const alertText = () => flat(within(card()).queryByRole('alert')?.textContent);
const combo = (name: string) => within(card()).queryByRole('combobox', { name });
const toast = () => screen.queryAllByRole('status').find((s) => flat(s.textContent).includes('Cash saved')) ?? null;
const dialog = () => screen.queryByRole('dialog', { name: 'Undo cash edit' });
const toggle = () => within(card()).queryByRole('button', { name: /Past edits/ });

const save = () => must<HTMLButtonElement>(() => button('Save'), 'Save button');
const click = async (query: () => Element | null | undefined, what: string) => userEvent.click(await must(query, what));
const loaded = () => must(() => screen.queryByTestId('cash-account'), 'the cash row');

async function open() {
  await loaded();
  await click(pencil, 'the pencil');
  return must<HTMLInputElement>(field, 'the amount field');
}
async function type(value: string) {
  const input = await must<HTMLInputElement>(field, 'the amount field');
  await userEvent.clear(input);
  if (value !== '') await userEvent.type(input, value);
}
const choose = (name: string) => click(() => radio(name), 'radio ' + name);
// the options may still be loading when the list opens
const pick = async (name: string, option: string) => {
  await click(() => combo(name), name + ' select');
  await click(() => screen.queryAllByRole('option').find((o) => flat(o.textContent) === option), 'option ' + option);
};
async function saveCorrection(value = '950') {
  await open();
  await type(value);
  await choose('Correction');
  await userEvent.click(await save());
}
async function openPast() {
  await loaded();
  await click(toggle, 'the Past edits toggle');
}
// the smallest element of the card that holds both the text and an Undo button
function pastUndo(second: string): HTMLElement | null {
  const rows = [...card().querySelectorAll<HTMLElement>('*')].filter(
    (el) => flat(el.textContent).includes(second) && within(el).queryAllByRole('button', { name: 'Undo' }).length === 1,
  );
  const row = rows[rows.length - 1];
  return row ? within(row).getByRole('button', { name: 'Undo' }) : null;
}

beforeEach(() => {
  localStorage.clear();
  vi.stubEnv('TZ', 'Europe/Kyiv');
});
afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('CashCard: closed and open', () => {
  it('1 closed: the row, its balance and a kit pencil button', async () => {
    stubApi();
    renderScreen();
    await loaded();
    const p = await must(pencil, 'the pencil');
    expect(p).toHaveClass('btn', 'btn-secondary', 'btn-icon');
    expect(screen.getByTestId('cash-account')).toHaveTextContent(/Cash in hand.*1\s250\.00/);
    expect(field()).toBeNull();
  });

  it('1 no cash account: no pencil', async () => {
    stubApi({ noCash: true });
    renderScreen();
    await loaded();
    expect(pencil()).toBeNull();
  });

  it('1 null balance: no pencil', async () => {
    stubApi({ balance: null });
    renderScreen();
    await loaded();
    expect(pencil()).toBeNull();
  });

  it('2 open: field focused and prefilled, no pencil, Cancel and Save', async () => {
    stubApi();
    renderScreen();
    const input = await open();
    expect(input).toHaveFocus();
    expect(input.value).toBe(plain('1250.00'));
    expect(pencil()).toBeNull();
    expect(cardText()).toContain('₴');
    expect(button('Cancel')).toHaveClass('btn', 'btn-secondary');
    expect(button('Save')).toHaveClass('btn', 'btn-primary');
  });

  it('2 open: "Past edits" is hidden', async () => {
    stubApi({ edits: EDITS });
    renderScreen();
    await loaded();
    await must(toggle, 'the toggle while closed');
    await open();
    expect(toggle()).toBeNull();
  });

  it('2 negative balance: the field starts empty, with no alert yet', async () => {
    stubApi({ balance: '-20.00' });
    renderScreen();
    const input = await open();
    expect(input.value).toBe('');
    expect(alertText()).toBe('');
    expect(await save()).toBeDisabled();
  });

  it('2 Cancel closes the editor and gives focus back to the pencil', async () => {
    const api = stubApi();
    renderScreen();
    await open();
    await click(() => button('Cancel'), 'Cancel');
    expect(field()).toBeNull();
    await waitFor(() => expect(pencil()).toHaveFocus());
    expect(api.posts()).toHaveLength(0);
  });
});

describe('CashCard: reading the amount', () => {
  async function expectRefused(value: string) {
    stubApi();
    renderScreen();
    const input = await open();
    await type(value);
    expect(alertText()).toBe(INVALID);
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(radioNames()).not.toContain('Correction');
    expect(within(card()).queryByRole('radiogroup', { name: 'What was it' })).toBeNull();
    expect(await save()).toBeDisabled();
  }

  it('4 invalid: an emptied field is not 0', async () => expectRefused(''));
  it('4 invalid: -50', async () => expectRefused('-50'));
  it('3 invalid: 3 decimals', async () => expectRefused('950.001'));
  it('3 invalid: 13 digits', async () => expectRefused('1234567890123'));
  it('3 invalid: letters', async () => expectRefused('12a'));

  it('3 valid: 12 digits and 2 decimals, exact to the kopeck', async () => {
    stubApi();
    renderScreen();
    const input = await open();
    await type('999999999999.99');
    await hasText(uahExact('999999998749.99') + ' more than the app has. What was it?');
    expect(input).not.toHaveAttribute('aria-invalid', 'true');
  });

  it('3 a narrow no-break space and a comma: "1 400,5"', async () => {
    const api = stubApi();
    renderScreen();
    await open();
    await type('1' + NNBSP + '400,5');
    await hasText(uahExact('150.50') + ' more than the app has. What was it?');
    await choose('Income');
    await userEvent.click(await save());
    await waitFor(() => expect(api.posts()).toHaveLength(1));
    expect(api.posts()[0].body).toEqual({ counted: '1400.50', expected: '1250.00', kind: 'income', category: null, subcategory: null });
  });

  it('focus kopeck: 1249.99 is 0.01 less', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('1249.99');
    await hasText(uahExact('0.01') + ' less than the app has. What was it?');
  });

  it('focus typed 0 is a real amount', async () => {
    const api = stubApi();
    renderScreen();
    await open();
    await type('0');
    await hasText(uahExact('1250.00') + ' less than the app has. What was it?');
    await choose('Correction');
    await userEvent.click(await save());
    await waitFor(() => expect(api.posts()).toHaveLength(1));
    expect(api.posts()[0].body).toEqual({ counted: '0.00', expected: '1250.00', kind: 'correction', category: null, subcategory: null });
  });

  it('4 equal: says so, no choice, Save off', async () => {
    stubApi();
    renderScreen();
    await open();
    await hasText(SAME);
    expect(within(card()).queryByRole('radiogroup', { name: 'What was it' })).toBeNull();
    expect(await save()).toBeDisabled();
    await type('1250');
    await hasText(SAME);
    expect(await save()).toBeDisabled();
  });
});

describe('CashCard: the choice', () => {
  it('5 less: Spending or Correction, nothing chosen, Save off', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('950');
    await hasText(uahExact('300.00') + ' less than the app has. What was it?');
    await must(() => within(card()).queryByRole('radiogroup', { name: 'What was it' }), 'the choice');
    expect(radioNames()).toEqual(['Spending', 'Correction']);
    expect(checked()).toHaveLength(0);
    expect(await save()).toBeDisabled();
  });

  it('5 more: Income or Correction, nothing chosen, Save off', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('1400');
    await hasText(uahExact('150.00') + ' more than the app has. What was it?');
    await must(() => radio('Income'), 'Income');
    expect(radioNames()).toEqual(['Income', 'Correction']);
    expect(checked()).toHaveLength(0);
    expect(await save()).toBeDisabled();
  });

  it('focus typing 1400 digit by digit chooses nothing by itself', async () => {
    stubApi();
    renderScreen();
    const input = await open();
    await userEvent.clear(input);
    for (const digit of '1400') {
      await userEvent.type(input, digit);
      await must(() => within(card()).queryByRole('radiogroup', { name: 'What was it' }), 'the choice');
      expect(checked()).toHaveLength(0);
      expect(await save()).toBeDisabled();
    }
  });

  it('5 a choice the new sign does not offer no longer counts', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('950');
    await choose('Spending');
    await pick('Category', 'Food');
    expect(await save()).toBeEnabled();
    await type('1400');
    await must(() => radio('Income'), 'Income');
    expect(checked()).toHaveLength(0);
    expect(await save()).toBeDisabled();
    expect(combo('Category')).toBeNull();
  });

  it('6 note for Spending', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('950');
    await choose('Spending');
    await hasText(NOTE_SPENDING);
  });

  it('6 note for Income', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('1400');
    await choose('Income');
    await hasText(NOTE_INCOME);
    expect(combo('Category')).toBeNull();
    expect(await save()).toBeEnabled();
  });

  it('6 note for Correction', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('950');
    await choose('Correction');
    await hasText(NOTE_CORRECTION);
    expect(combo('Category')).toBeNull();
    expect(await save()).toBeEnabled();
  });

  it('7 Spending: categories without Income, Debts, Investments, Credit; Save off until one is picked', async () => {
    stubApi();
    renderScreen();
    await open();
    await type('950');
    await choose('Spending');
    const category = await must(() => combo('Category'), 'Category select');
    expect(flat(category.textContent)).toBe('Choose…');
    await userEvent.click(category);
    await waitFor(() => expect(screen.queryAllByRole('option').map((o) => o.textContent)).toEqual(['Food', 'Fun']));
    await userEvent.keyboard('{Escape}');
    expect(await save()).toBeDisabled();
    await pick('Category', 'Food');
    expect(await save()).toBeEnabled();
  });

  it('7 Spending: "No subcategory" is first and posts null', async () => {
    const api = stubApi();
    renderScreen();
    await open();
    await type('950');
    await choose('Spending');
    await pick('Category', 'Food');
    const sub = await must(() => combo('Subcategory'), 'Subcategory select');
    expect(await listOptions(userEvent, sub)).toEqual(['No subcategory', 'Bakery', 'Groceries']);
    await userEvent.click(await save());
    await waitFor(() => expect(api.posts()).toHaveLength(1));
    expect(api.posts()[0].body).toEqual({ counted: '950.00', expected: '1250.00', kind: 'spending', category: 'Food', subcategory: null });
  });

  it('7 another category resets the subcategory', async () => {
    const api = stubApi();
    renderScreen();
    await open();
    await type('950');
    await choose('Spending');
    await pick('Category', 'Food');
    await pick('Subcategory', 'Groceries');
    await pick('Category', 'Fun');
    expect(flat(combo('Subcategory')?.textContent)).toBe('No subcategory');
    await userEvent.click(await save());
    await waitFor(() => expect(api.posts()).toHaveLength(1));
    expect(api.posts()[0].body).toMatchObject({ category: 'Fun', subcategory: null });
  });

  it('7 Correction after a picked category sends null for both', async () => {
    const api = stubApi();
    renderScreen();
    await open();
    await type('950');
    await choose('Spending');
    await pick('Category', 'Food');
    await pick('Subcategory', 'Groceries');
    await choose('Correction');
    await userEvent.click(await save());
    await waitFor(() => expect(api.posts()).toHaveLength(1));
    expect(api.posts()[0].body).toEqual({ counted: '950.00', expected: '1250.00', kind: 'correction', category: null, subcategory: null });
  });
});

describe('CashCard: save', () => {
  it('8 posts the typed amount, the server balance as expected, and no authorization header', async () => {
    const api = stubApi({ balance: '1250.5' });
    renderScreen();
    await open();
    await type('950');
    await choose('Spending');
    await pick('Category', 'Food');
    await pick('Subcategory', 'Groceries');
    await userEvent.click(await save());
    await waitFor(() => expect(api.posts()).toHaveLength(1));
    const p = api.posts()[0];
    expect(p.url).toBe('/api/cash-edits');
    expect(p.auth).toBeNull();
    expect(p.body).toEqual({ counted: '950.00', expected: '1250.5', kind: 'spending', category: 'Food', subcategory: 'Groceries' });
  });

  it('8 a double click posts once', async () => {
    let release: (r: Response) => void = () => undefined;
    const api = stubApi({
      post: () =>
        new Promise<Response>((r) => {
          release = r;
        }),
    });
    renderScreen();
    await open();
    await type('950');
    await choose('Correction');
    await userEvent.dblClick(await save());
    expect(api.posts()).toHaveLength(1);
    release(json(edit('ce-x', { kind: 'correction' }), 201));
    await must(toast, 'the toast');
    expect(api.posts()).toHaveLength(1);
  });

  async function expectSaved(value: string, kind: string, message: string) {
    stubApi();
    const view = renderScreen();
    await open();
    await type(value);
    await choose(kind);
    if (kind === 'Spending') await pick('Category', 'Food');
    await userEvent.click(await save());
    const t = await must(toast, 'the toast');
    expect(flat(t.textContent)).toContain(flat(message));
    expect(within(t).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    expect(field()).toBeNull();
    await waitFor(() => expect(pencil()).toHaveFocus());
    await waitFor(() => expect(flat(screen.getByTestId('cash-account').textContent)).toContain(flat(uahExact(value + '.00'))));
    await waitFor(() => expect(view.allStale()).toBe(true));
  }

  it('9 saved spending: editor closed, toast, new balance, six lists refreshed', async () =>
    expectSaved('950', 'Spending', 'Cash saved, ' + uahExact('300.00') + ' spending'));
  it('9 saved income', async () => expectSaved('1400', 'Income', 'Cash saved, ' + uahExact('150.00') + ' income'));
  it('9 saved correction', async () => expectSaved('950', 'Correction', 'Cash saved, ' + uahExact('300.00') + ' correction'));

  it('9 the toast Undo deletes that edit at once, with no dialog', async () => {
    const api = stubApi();
    const view = renderScreen();
    await saveCorrection();
    const t = await must(toast, 'the toast');
    view.invalidate.mockClear();
    await userEvent.click(within(t).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(api.deletes()).toHaveLength(1));
    expect(api.deletes()[0].url).toBe('/api/cash-edits/ce%2Fnew%201');
    expect(api.deletes()[0].auth).toBeNull();
    expect(dialog()).toBeNull();
    await waitFor(() => expect(view.allStale()).toBe(true));
  });

  it('9 a failed toast Undo says so and keeps the action', async () => {
    stubApi({ del: () => json({ detail: 'boom' }, 500) });
    renderScreen();
    await saveCorrection();
    const t = await must(toast, 'the toast');
    await userEvent.click(within(t).getByRole('button', { name: 'Undo' }));
    const failed = await must(() => screen.queryByText('Undo failed, try again')?.closest('[role="status"]'), 'the failure');
    expect(within(failed as HTMLElement).getByRole('button', { name: 'Undo' })).toBeEnabled();
  });
});

describe('CashCard: refusals', () => {
  const stale = (n: number, state: State) => {
    if (n > 0) return undefined;
    state.balance = '1100.00';
    return json({ detail: 'cash in hand is now 1100.00' }, 409);
  };
  const STALE = 'Cash is now ' + uahExact('1100.00') + '. Check the difference and save again';

  async function saveStale(api: ReturnType<typeof stubApi>) {
    await open();
    await type('950');
    await choose('Spending');
    await pick('Category', 'Food');
    await pick('Subcategory', 'Groceries');
    const before = api.gets('/api/accounts').length;
    await userEvent.click(await save());
    await waitFor(() => expect(alertText()).toBe(flat(STALE)));
    return before;
  }

  it('10 stale: accounts read again, amount and choice kept, difference follows', async () => {
    const api = stubApi({ post: stale });
    renderScreen();
    const before = await saveStale(api);
    expect(api.gets('/api/accounts').length).toBeGreaterThan(before);
    expect(field()?.value).toBe('950');
    expect(radio('Spending')).toBeChecked();
    expect(flat(combo('Category')?.textContent)).toBe('Food');
    expect(flat(combo('Subcategory')?.textContent)).toBe('Groceries');
    await hasText(uahExact('150.00') + ' less than the app has. What was it?');
    expect(toast()).toBeNull();
  });

  it('focus the second save after a stale 409 sends the new expected', async () => {
    const api = stubApi({ post: stale });
    renderScreen();
    await saveStale(api);
    await hasText(uahExact('150.00') + ' less than');
    await userEvent.click(await save());
    await waitFor(() => expect(api.posts()).toHaveLength(2));
    expect((api.posts()[0].body as PostBody).expected).toBe('1250.00');
    expect(api.posts()[1].body).toEqual({ counted: '950.00', expected: '1100.00', kind: 'spending', category: 'Food', subcategory: 'Groceries' });
    await must(toast, 'the toast');
    expect(screen.queryByText(/Check the difference/)).toBeNull();
  });

  it('10 the stale alert goes when the amount changes', async () => {
    const api = stubApi({ post: stale });
    renderScreen();
    await saveStale(api);
    await type('900');
    expect(alertText()).toBe('');
  });

  async function expectServerText(status: number, detail: string) {
    const api = stubApi({ post: () => json({ detail }, status) });
    renderScreen();
    await open();
    await type('950');
    await choose('Correction');
    const before = api.gets('/api/accounts').length;
    await userEvent.click(await save());
    await waitFor(() => expect(alertText()).toBe(detail));
    expect(api.gets('/api/accounts')).toHaveLength(before);
    expect(field()?.value).toBe('950');
    expect(radio('Correction')).toBeChecked();
    expect(toast()).toBeNull();
  }

  it('10 another 409 shows the server text and changes nothing else', async () => expectServerText(409, 'this edit is not allowed now'));
  it('10 a 400 shows the server text', async () => expectServerText(400, 'category is required'));
});

describe('CashCard: past edits', () => {
  it('11 closed at first, with the count; opens on click', async () => {
    stubApi({ edits: EDITS });
    renderScreen();
    await loaded();
    const t = await must(toggle, 'the toggle');
    expect(t).toHaveAttribute('aria-expanded', 'false');
    expect(flat(t.textContent)).toContain('4');
    expect(cardText()).not.toContain('Cash and total only');
    await userEvent.click(t);
    expect(t).toHaveAttribute('aria-expanded', 'true');
    await hasText('Cash and total only');
  });

  it('11 rows: kind, second line and signed difference, in the order the API gives', async () => {
    stubApi({ edits: EDITS });
    renderScreen();
    await openPast();
    const lines = ['23 Dec · Food · Groceries', '12 Dec · Cash and total only', '23 Dec · Income', '5 Dec · Fun'];
    await hasText(lines[0]);
    const all = cardText();
    const at = lines.map((l) => all.indexOf(l));
    expect(at.every((i) => i >= 0), 'every second line').toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
    for (const kind of ['Spending', 'Correction', 'Income']) expect(all).toContain(kind);
    expect(all).toContain(flat(uahExact('-300.00')));
    expect(all).toContain(flat('+' + uahExact('40.00')));
    expect(all).toContain(flat('+' + uahExact('150.00')));
    const undo = within(card()).getAllByRole('button', { name: 'Undo' });
    expect(undo).toHaveLength(4);
    expect(undo[0]).toHaveClass('btn', 'btn-ghost');
  });

  it('11 no edits: the list is read and there is no toggle', async () => {
    const api = stubApi();
    renderScreen();
    await loaded();
    await waitFor(() => expect(api.gets('/api/cash-edits')).toHaveLength(1));
    expect(toggle()).toBeNull();
    expect(cardText()).not.toContain('Past edits');
  });

  it('11 the list failed to load', async () => {
    stubApi({ listFails: true });
    renderScreen();
    await loaded();
    await hasText("Past edits didn't load");
  });

  it('12 Undo opens the dialog; Cancel deletes nothing', async () => {
    const api = stubApi({ edits: EDITS });
    renderScreen();
    await openPast();
    await click(() => pastUndo('23 Dec · Food · Groceries'), 'the row Undo');
    const d = await must(dialog, 'the dialog');
    expect(flat(d.textContent)).toContain(flat('23 Dec: spending, ' + uahExact('-300.00')));
    await userEvent.click(within(d).getByRole('button', { name: 'Cancel' }));
    expect(dialog()).toBeNull();
    expect(api.deletes()).toHaveLength(0);
  });

  it('12 the dialog Undo deletes that edit and refreshes the six lists', async () => {
    const api = stubApi({ edits: EDITS });
    const view = renderScreen();
    await openPast();
    await click(() => pastUndo('12 Dec · Cash and total only'), 'the row Undo');
    const d = await must(dialog, 'the dialog');
    expect(flat(d.textContent)).toContain(flat('12 Dec: correction, +' + uahExact('40.00')));
    await userEvent.click(within(d).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(dialog()).toBeNull());
    expect(api.deletes().map((c) => [c.url, c.auth])).toEqual([['/api/cash-edits/ce-2', null]]);
    await waitFor(() => expect(view.allStale()).toBe(true));
  });

  async function undoFromList(second: string) {
    await openPast();
    await click(() => pastUndo(second), 'the row Undo');
    const d = await must(dialog, 'the dialog');
    await userEvent.click(within(d).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(dialog()).toBeNull());
  }

  it('12 the toast about the same edit goes away', async () => {
    stubApi({ edits: EDITS });
    renderScreen();
    await saveCorrection();
    await must(toast, 'the toast');
    // the new edit is today's correction from the stub: 23 Dec, cash and total only
    await undoFromList('23 Dec · Cash and total only');
    await waitFor(() => expect(toast()).toBeNull());
  });

  it('12 the toast about another edit stays', async () => {
    stubApi({ edits: EDITS });
    renderScreen();
    await saveCorrection();
    await must(toast, 'the toast');
    await undoFromList('12 Dec · Cash and total only');
    expect(toast()).not.toBeNull();
  });
});

describe('CashCard: slow answers', () => {
  // holds every request of one method until release() is called
  function hold(method: string) {
    const inner = globalThis.fetch;
    let release = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === method) await gate;
      return inner(input, init);
    });
    return () => release();
  }

  it('Cancel is off while a save runs', async () => {
    stubApi();
    const release = hold('POST');
    renderScreen();
    await saveCorrection();
    await waitFor(() => expect(button('Cancel')).toBeDisabled());
    release();
    await must(toast, 'the toast');
    expect(field()).toBeNull();
  });

  it('a failed toast Undo gets a full 8 s of its own', async () => {
    stubApi({ del: () => json({ detail: 'boom' }, 500) });
    renderScreen();
    await saveCorrection();
    const saved = await must(toast, 'the toast');
    const timers = vi.spyOn(globalThis, 'setTimeout');
    await userEvent.click(within(saved).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Undo failed, try again'));
    expect(timers.mock.calls.filter((c) => c[1] === 8000)).toHaveLength(1);
    timers.mockRestore();
  });

  it.each([204, 500])('a late answer (%i) to the Undo of one edit leaves the toast of the next one', async (status) => {
    const api = stubApi({
      post: (n) => (n === 1 ? json(edit('ce-9', { kind: 'correction', difference: '-50.00', counted: '900.00' }), 201) : undefined),
      del: () => (status === 204 ? noContent() : json({ detail: 'boom' }, status)),
    });
    const release = hold('DELETE');
    renderScreen();
    await saveCorrection();
    await userEvent.click(within(await must(toast, 'the toast')).getByRole('button', { name: 'Undo' }));
    await saveCorrection('900');
    const next = 'Cash saved, ' + uahExact('50.00') + ' correction';
    await waitFor(() => expect(flat(toast()?.textContent)).toContain(flat(next)));
    release();
    await waitFor(() => expect(api.deletes()).toHaveLength(1));
    await waitFor(() => expect(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' })).toBeEnabled());
    expect(flat(screen.getByRole('status').textContent)).toContain(flat(next));
  });
});

describe('Cash card with base EUR (MF-50/T5 A6)', () => {
  beforeEach(() => setBaseCurrency('EUR'));
  afterEach(() => setBaseCurrency('UAH'));

  const openEditor = async () => {
    stubApi();
    renderScreen();
    await loaded();
    await click(pencil, 'the pencil');
    return must(() => card().querySelector<HTMLElement>('.acct-cash-editor'), 'the editor');
  };

  it('labels the counted amount with EUR', async () => {
    await openEditor();
    expect(within(card()).queryByLabelText('I have now, EUR')).not.toBeNull();
  });

  it('puts € by the counted amount', async () => {
    const editor = await openEditor();
    expect(editor.querySelector('.field-suffix-unit')?.textContent?.trim()).toBe('€');
  });
});
