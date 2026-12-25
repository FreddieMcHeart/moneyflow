import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta, NotCountedRow, RulingChange, TransactionsScreen as TxData, TxRow } from '../api';
import metaMock from '../mocks/meta.json';
import { pickOption } from '../test/select';
import { TransactionsScreen } from './Transactions';

// MF-48/T2: "Don't count" on the Transactions page. Synthetic data only.

const META = metaMock as unknown as Meta;
const TITLE = "Don't count this transaction";
const NOTE = 'It leaves its group and every total. You can undo it.';
const FIVE = ['transactions', 'cycle', 'months', 'plan', 'accounts'];
const REFUSAL = "this income is set as the income of 2099-01, it can't be left out";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

const row = (id: string, over: Partial<TxRow> = {}): TxRow => ({
  transaction_id: id,
  part: 0,
  date: '2099-01-02',
  description: 'Row ' + id,
  account: 'Main card',
  category: 'Food',
  subcategory: 'Groceries',
  amount: '-120.50',
  currency: 'UAH',
  amount_uah: null,
  mcc: null,
  editable: true,
  ruled: false, salary: false,
  ...over,
});

const skipped = (id: string, over: Partial<NotCountedRow> = {}): NotCountedRow => ({
  transaction_id: id,
  date: '2099-01-05',
  description: 'Skipped ' + id,
  account: 'Main card',
  amount: '-120.50',
  currency: 'UAH',
  note: 'Reason ' + id,
  ...over,
});

const GROUP = {
  category: 'Food',
  subcategory: 'Groceries',
  count: 3,
  total: '-361.50',
  rows: [row('tx-1'), row('tx-2'), row('bank/a:1')],
};

const DATA: TxData = {
  month: '2099-01',
  to_review: [row('tx-r', { category: null, subcategory: null })],
  groups: [GROUP],
  not_counted: [],
};

const MARKED: TxData = {
  ...DATA,
  not_counted: [skipped('nc-1'), skipped('bank/b:2', { amount: '-30.00' })],
};

const CATS = {
  categories: [
    { category: 'Food', subcategories: [null, 'Bakery', 'Groceries'] },
    { category: 'Fun', subcategories: ['Cinema'] },
  ],
};

type Call = { url: string; method: string; body: unknown };
type Write = (method: string, url: string) => Response | Promise<Response>;

function stubFetch(opts: { data?: TxData; history?: RulingChange[]; write?: Write } = {}) {
  const calls: Call[] = [];
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    calls.push({ url, method, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined });
    if (url.startsWith('/api/meta')) return Promise.resolve(json(META));
    if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
    if (/^\/api\/transactions\/[^/]+\/history/.test(url)) return Promise.resolve(json(opts.history ?? []));
    if (/^\/api\/transactions\/[^/]+\/(category|not-counted)/.test(url))
      return Promise.resolve((opts.write ?? (() => json({})))(method, url));
    if (url.startsWith('/api/transactions')) return Promise.resolve(json(opts.data ?? DATA));
    return Promise.reject(new Error('unexpected url ' + url));
  });
  vi.stubGlobal('fetch', fn);
  return calls;
}

function renderScreen(entry = '/transactions') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <TransactionsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const invalidated = () =>
    new Set(invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] } | undefined)?.queryKey?.[0]));
  return { invalidated, reset: () => invalidate.mockClear() };
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    media: '',
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }));
});

const flat = (el: HTMLElement) => (el.textContent ?? '').replace(/\s+/g, ' ');
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET');
const rowOf = async (text: string) => (await screen.findByText(text)).closest('tr') as HTMLElement;
const section = () => screen.findByRole('region', { name: 'Not counted' });

async function openEditor(id: string) {
  await userEvent.click(await screen.findByText('Row ' + id));
  return screen.findByRole('dialog', { name: 'Change category' });
}

async function openMark(id = 'tx-1') {
  const editor = await openEditor(id);
  await userEvent.click(within(editor).getByRole('button', { name: "Don't count" }));
  const dialog = await screen.findByRole('dialog', { name: TITLE });
  return {
    dialog,
    reason: within(dialog).getByRole('textbox', { name: 'Reason' }) as HTMLInputElement,
    save: within(dialog).getByRole('button', { name: 'Save' }),
    cancel: within(dialog).getByRole('button', { name: 'Cancel' }),
  };
}

async function mark(reasonText: string, id = 'tx-1') {
  const { reason, save } = await openMark(id);
  await userEvent.type(reason, reasonText);
  await userEvent.click(save);
}

function deferred() {
  let resolve: (r: Response) => void = () => undefined;
  const promise = new Promise<Response>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

// A write stub whose first DELETE fails.
function failFirstDelete(): Write {
  let failed = false;
  return (method) => {
    if (method !== 'DELETE' || failed) return json({});
    failed = true;
    return json({ detail: 'mock failure' }, 500);
  };
}

describe('MF-48/T2 the "Don\'t count" dialog', () => {
  it.each(['tx-1', 'tx-r'])('1: the editor of %s has a "Don\'t count" button', async (id) => {
    stubFetch();
    renderScreen();
    const editor = await openEditor(id);
    expect(within(editor).getByRole('button', { name: "Don't count" })).toBeInTheDocument();
  });

  it('2: it swaps the editor for the dialog with the row line, field, note and buttons; focus is in the field', async () => {
    const calls = stubFetch();
    renderScreen();
    const { dialog, reason } = await openMark();
    expect(screen.queryByRole('dialog', { name: 'Change category' })).toBeNull();
    expect(screen.getAllByRole('dialog')).toHaveLength(1);
    expect(flat(dialog)).toMatch(/Row tx-1 · −120\.50 ₴ · (2099-01-02|2 Jan)/);
    expect(reason).toHaveAttribute('placeholder', 'For example: paid for a friend');
    expect(within(dialog).getByText(NOTE)).toBeInTheDocument();
    expect(reason).toHaveFocus();
    expect(writes(calls)).toEqual([]);
  });

  it.each(['Escape', 'Cancel', 'backdrop'])('2: %s closes the whole dialog and sends nothing', async (how) => {
    const calls = stubFetch();
    renderScreen();
    const { dialog, reason, cancel } = await openMark();
    await userEvent.type(reason, 'paid for a friend');
    if (how === 'Escape') await userEvent.keyboard('{Escape}');
    else await userEvent.click(how === 'Cancel' ? cancel : (dialog.parentElement as HTMLElement));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(writes(calls)).toEqual([]);
  });

  it('3: Save is off for an empty reason and for only spaces, on once there is text', async () => {
    stubFetch();
    renderScreen();
    const { reason, save } = await openMark();
    expect(save).toBeDisabled();
    await userEvent.type(reason, '   ');
    expect(save).toBeDisabled();
    await userEvent.type(reason, 'a');
    expect(save).toBeEnabled();
  });

  it('3: the field takes 200 characters and not a 201st', async () => {
    const calls = stubFetch();
    renderScreen();
    const { reason, save } = await openMark();
    expect(reason.maxLength).toBe(200);
    await userEvent.click(reason);
    await userEvent.paste('a'.repeat(200));
    expect(reason.value).toHaveLength(200);
    await userEvent.type(reason, 'b');
    expect(reason.value).toBe('a'.repeat(200));
    await userEvent.click(save);
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0].body).toEqual({ note: 'a'.repeat(200) });
  });

  it.each(['', '   '])('3: Enter with the reason "%s" sends nothing', async (text) => {
    const calls = stubFetch();
    renderScreen();
    const { reason } = await openMark();
    if (text) await userEvent.type(reason, text);
    await userEvent.type(reason, '{Enter}');
    expect(screen.getByRole('dialog', { name: TITLE })).toBeInTheDocument();
    expect(writes(calls)).toEqual([]);
  });

  it('3: Enter saves once when Save is on', async () => {
    const calls = stubFetch();
    renderScreen();
    const { reason } = await openMark();
    await userEvent.type(reason, 'paid for a friend{Enter}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(writes(calls)).toEqual([
      { url: '/api/transactions/tx-1/not-counted', method: 'PUT', body: { note: 'paid for a friend' } },
    ]);
  });

  it('4: Save sends the trimmed reason, closes, reads the five queries again and shows the toast', async () => {
    const calls = stubFetch();
    const { invalidated } = renderScreen();
    await mark('  paid for a friend  ');
    const toast = await screen.findByRole('status');
    expect(within(toast).getByText('Not counted')).toBeInTheDocument();
    expect(within(toast).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(writes(calls)).toEqual([
      { url: '/api/transactions/tx-1/not-counted', method: 'PUT', body: { note: 'paid for a friend' } },
    ]);
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
  });

  it('4: while the save runs both buttons are off and a double click sends one PUT', async () => {
    const put = deferred();
    const calls = stubFetch({ write: () => put.promise });
    renderScreen();
    const { reason, save, cancel } = await openMark();
    await userEvent.type(reason, 'gift');
    await userEvent.dblClick(save);
    await waitFor(() => expect(save).toBeDisabled());
    expect(cancel).toBeDisabled();
    put.resolve(json({}));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(writes(calls)).toHaveLength(1);
  });

  it('4: an id with a slash and a colon is encoded in the URL', async () => {
    const calls = stubFetch();
    renderScreen();
    await mark('gift', 'bank/a:1');
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0].url).toBe('/api/transactions/bank%2Fa%3A1/not-counted');
  });

  it('5: a refusal keeps the dialog with the typed reason and shows the server text', async () => {
    stubFetch({ write: () => json({ detail: REFUSAL }, 409) });
    const { invalidated } = renderScreen();
    await mark('paid for a friend');
    const dialog = screen.getByRole('dialog', { name: TITLE });
    expect(await within(dialog).findByText(REFUSAL)).toBeInTheDocument();
    expect(within(dialog).getByRole('textbox', { name: 'Reason' })).toHaveValue('paid for a friend');
    expect(within(dialog).getByRole('button', { name: 'Save' })).toBeEnabled();
    expect(within(dialog).getByRole('button', { name: 'Cancel' })).toBeEnabled();
    expect(screen.queryByRole('status')).toBeNull();
    expect(invalidated().size).toBe(0);
  });
});

describe('MF-48/T2 Undo', () => {
  it('6: Undo in the toast sends DELETE on the same path and reads the five queries again', async () => {
    const calls = stubFetch();
    const { invalidated, reset } = renderScreen();
    await mark('gift', 'bank/a:1');
    const toast = await screen.findByRole('status');
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
    reset();
    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(2));
    expect(writes(calls)[1]).toMatchObject({ method: 'DELETE', url: '/api/transactions/bank%2Fa%3A1/not-counted' });
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
  });

  it('6: Undo in the row sends DELETE with the encoded id and reads the five queries again', async () => {
    const calls = stubFetch({ data: MARKED });
    const { invalidated } = renderScreen();
    await userEvent.click(within(await rowOf('Skipped bank/b:2')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0]).toMatchObject({ method: 'DELETE', url: '/api/transactions/bank%2Fb%3A2/not-counted' });
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
  });

  it('6: after a not-counted Undo, the category toast Undo still sends DELETE .../category', async () => {
    const calls = stubFetch({ data: MARKED });
    renderScreen();
    await userEvent.click(within(await rowOf('Skipped nc-1')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    const editor = await openEditor('tx-1');
    await pickOption(userEvent, within(editor).getByLabelText('Category'), 'Fun');
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    const toast = await screen.findByRole('status');
    expect(within(toast).getByText('Category saved')).toBeInTheDocument();
    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(3));
    expect(writes(calls)[2]).toMatchObject({ method: 'DELETE', url: '/api/transactions/tx-1/category' });
  });

  it('7: a failed Undo from the row shows the toast, and its Undo retries the same transaction', async () => {
    const calls = stubFetch({ data: MARKED, write: failFirstDelete() });
    const { invalidated } = renderScreen();
    await userEvent.click(within(await rowOf('Skipped bank/b:2')).getByRole('button', { name: 'Undo' }));
    const toast = await screen.findByRole('status');
    expect(within(toast).getByText('Undo failed, try again')).toBeInTheDocument();
    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(2));
    expect(writes(calls).map((c) => c.method + ' ' + c.url)).toEqual([
      'DELETE /api/transactions/bank%2Fb%3A2/not-counted',
      'DELETE /api/transactions/bank%2Fb%3A2/not-counted',
    ]);
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
  });

  it('7: a failed Undo from the toast shows the failure, and its Undo retries the same transaction', async () => {
    const calls = stubFetch({ write: failFirstDelete() });
    renderScreen();
    await mark('gift');
    await userEvent.click(within(await screen.findByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Undo failed, try again'));
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(3));
    expect(writes(calls).slice(1).map((c) => c.method + ' ' + c.url)).toEqual([
      'DELETE /api/transactions/tx-1/not-counted',
      'DELETE /api/transactions/tx-1/not-counted',
    ]);
  });
});

describe('MF-48/T2 the "Not counted" group', () => {
  it('8: it is the last section, with a count chip, its columns and an Undo per row', async () => {
    stubFetch({ data: MARKED });
    renderScreen();
    const group = await section();
    const headings = screen.getAllByRole('heading', { level: 2 });
    expect(headings[headings.length - 1]).toHaveTextContent(/^\s*Not counted\s*$/);
    expect(within(group).getByText('2')).toBeInTheDocument();
    const columns = within(group).getAllByRole('columnheader').map((c) => c.textContent);
    expect(columns).toHaveLength(6);
    expect(columns.slice(0, 5)).toEqual(['Date', 'Description', 'Account', 'Reason', 'Amount']);
    const first = await rowOf('Skipped nc-1');
    expect(flat(first)).toContain('Reason nc-1');
    expect(flat(first)).toContain('Main card');
    expect(flat(first)).toContain('−120.50 ₴');
    expect(within(group).getAllByRole('button', { name: 'Undo' })).toHaveLength(2);
  });

  it('8: it has no total, and its rows do not open the editor', async () => {
    stubFetch({ data: MARKED });
    renderScreen();
    const group = await section();
    expect(flat(group)).not.toMatch(/150\.50/);
    expect(within(group).queryByRole('button', { name: 'Edit category' })).toBeNull();
    await userEvent.click(within(group).getByText('Skipped nc-1'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it.each([
    ['ALL', 'USD', /−\$12(\.00)?(?!\d)/],
    ['UAH', 'USD', /−\$12(\.00)?(?!\d)/],
    ['USD', 'UAH', /−12(\.00)? ₴/],
  ])('8: in the %s view a %s row keeps its own currency', async (view, currency, amount) => {
    stubFetch({ data: { ...DATA, not_counted: [skipped('nc-1', { amount: '-12.00', currency })] } });
    renderScreen('/transactions?currency=' + view);
    await section();
    expect(flat(await rowOf('Skipped nc-1'))).toMatch(amount);
  });

  it('9: the group is hidden when the list is empty', async () => {
    stubFetch();
    renderScreen();
    await screen.findByText('Row tx-1');
    expect(screen.queryByRole('region', { name: 'Not counted' })).toBeNull();
  });

  it('9: a page where only not_counted has rows is not the empty state', async () => {
    stubFetch({ data: { month: '2099-01', to_review: [], groups: [], not_counted: [skipped('nc-1')] } });
    renderScreen();
    expect(within(await section()).getByText('Skipped nc-1')).toBeInTheDocument();
  });

  it('9: the subtitle count and the group total ignore not_counted', async () => {
    stubFetch({ data: MARKED });
    renderScreen();
    await section();
    expect(screen.getByText('2099-01 · 4 transactions')).toBeInTheDocument();
    const group = screen.getByRole('region', { name: /^Food +Groceries$/ });
    expect(flat(group)).toContain('−361.50 ₴');
  });
});

describe('MF-48/T2 history lines', () => {
  const change = (old: RulingChange['old'], next: RulingChange['new']): RulingChange => ({
    seq: 1,
    transaction_id: 'tx-1',
    old,
    new: next,
    source: 'app',
    created_at: '2099-01-04T10:30:00',
  });
  const marked = { not_counted: true as const, note: 'paid for a friend' };

  it.each([
    ['a mark', change({ category: 'Food', subcategory: 'Groceries' }, marked), /10:30 Food Groceries Not counted: paid for a friend/],
    ['an undo', change(marked, null), /10:30 Not counted Counted again/],
    ['a mark with no category', change({ category: null, subcategory: null }, marked), /10:30 — Not counted: paid for a friend/],
  ])('10: %s', async (_name, entry, line) => {
    stubFetch({ history: [entry] });
    renderScreen();
    const editor = await openEditor('tx-1');
    // the arrow and the chevron are svg, so they leave only spaces
    await waitFor(() => expect(flat(editor).replace(/ +/g, ' ')).toMatch(line));
  });
});

describe('MF-48/T2 undo while another one runs', () => {
  it('Undo is off while its request runs, so a second click sends nothing', async () => {
    let finish: (r: Response) => void = () => undefined;
    const calls = stubFetch({ data: MARKED, write: () => new Promise<Response>((ok) => { finish = ok; }) });
    renderScreen();
    const button = within(await rowOf('Skipped nc-1')).getByRole('button', { name: 'Undo' });
    await userEvent.click(button);
    await waitFor(() => expect(button).toBeDisabled());
    await userEvent.click(button);
    expect(writes(calls)).toHaveLength(1);
    finish(json({}));
    await waitFor(() => expect(button).toBeEnabled());
  });

  it('a successful Undo from the toast closes the toast', async () => {
    stubFetch();
    renderScreen();
    await mark('gift');
    await userEvent.click(within(await screen.findByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument());
  });

  it('Undo of another row leaves the failed toast as it is', async () => {
    const calls = stubFetch({ data: MARKED, write: failFirstDelete() });
    renderScreen();
    await userEvent.click(within(await rowOf('Skipped nc-1')).getByRole('button', { name: 'Undo' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Undo failed, try again');
    const other = within(await rowOf('Skipped bank/b:2')).getByRole('button', { name: 'Undo' });
    await waitFor(() => expect(other).toBeEnabled());
    await userEvent.click(other);
    await waitFor(() => expect(writes(calls)).toHaveLength(2));
    await waitFor(() => expect(other).toBeEnabled());
    expect(screen.getByRole('status')).toHaveTextContent('Undo failed, try again');
  });
});

describe('MF-48/T2 review findings', () => {
  it('Undo stays off until the page is read again, so the same row is not undone twice', async () => {
    let reads = 0;
    let finish: (r: Response) => void = () => undefined;
    const calls = stubFetch({ data: MARKED });
    const base = globalThis.fetch;
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const isRead = (init?.method ?? 'GET') === 'GET' && /^\/api\/transactions(\?|$)/.test(String(input));
      if (isRead && ++reads > 1) return new Promise<Response>((ok) => { finish = ok; });
      return base(input, init);
    });
    renderScreen();
    const button = within(await rowOf('Skipped nc-1')).getByRole('button', { name: 'Undo' });
    await userEvent.click(button);
    await waitFor(() => expect(reads).toBe(2));
    await userEvent.click(button);
    expect(writes(calls)).toHaveLength(1);
    finish(json(DATA));
    await waitFor(() => expect(screen.queryByText('Skipped nc-1')).not.toBeInTheDocument());
  });

  it('a failed Undo starts the time of the toast again', async () => {
    stubFetch({ write: failFirstDelete() });
    renderScreen();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await mark('gift');
      const toast = await screen.findByRole('status');
      await act(() => vi.advanceTimersByTimeAsync(7000));
      fireEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
      await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Undo failed, try again'));
      await act(() => vi.advanceTimersByTimeAsync(3000));
      expect(screen.getByRole('status')).toHaveTextContent('Undo failed, try again');
    } finally {
      vi.useRealTimers();
    }
  });
});
