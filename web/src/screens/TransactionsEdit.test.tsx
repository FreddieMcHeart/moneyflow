import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta, RulingChange, TransactionsScreen as TxData, TxRow } from '../api';
import metaMock from '../mocks/meta.json';
import { listOptions, pickOption } from '../test/select';
import { TransactionsScreen } from './Transactions';

// MF-31/T5 items 3-8. Labels come from the approved boards "MF-31 / Edit category / 1..5":
// button "Edit category"; selects "Category" and "Subcategory" (option "none"); buttons "Save" and
// "Undo"; heading "Change history"; empty text; chip "Edited". The page toolbar already has a select
// named "Category", so the editor is found as the nearest ancestor of its Save button that holds a
// "Subcategory" select.

const META = metaMock as unknown as Meta;
const TOKEN_KEY = 'mf-write-token';
const EMPTY = 'No changes yet. The category comes from the rules.';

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
  ruled: false,
  ...over,
});

const DATA: TxData = {
  month: '2099-01',
  to_review: [],
  groups: [
    {
      category: 'Food',
      subcategory: 'Groceries',
      count: 3,
      total: '-361.50',
      rows: [row('tx-1'), row('tx-2', { ruled: true }), row('tx-3', { editable: false })],
    },
  ],
};

const CATS = {
  categories: [
    { category: 'Food', subcategories: [null, 'Bakery', 'Groceries'] },
    { category: 'Fun', subcategories: ['Cinema', 'Games'] },
    { category: 'Pets', subcategories: [] },
  ],
};

const HISTORY: RulingChange[] = [
  {
    seq: 2,
    transaction_id: 'tx-2',
    old: { category: 'Eating out', subcategory: null },
    new: { category: 'Food', subcategory: 'Groceries' },
    source: 'app',
    created_at: '2099-01-04T10:30:00',
  },
  {
    seq: 1,
    transaction_id: 'tx-2',
    old: { category: 'Food', subcategory: 'Groceries' },
    new: { category: 'Fun', subcategory: 'Cinema' },
    source: 'app',
    created_at: '2099-01-03T09:15:00',
  },
];

type Call = { url: string; method: string; headers: Record<string, string>; body: unknown };

function stubFetch(opts: { history?: RulingChange[]; write?: (method: string) => Response } = {}) {
  const calls: Call[] = [];
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    calls.push({
      url,
      method,
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
    });
    if (url.startsWith('/api/meta')) return Promise.resolve(json(META));
    if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
    if (/^\/api\/transactions\/[^/]+\/history/.test(url)) return Promise.resolve(json(opts.history ?? []));
    if (/^\/api\/transactions\/[^/]+\/category/.test(url)) return Promise.resolve((opts.write ?? (() => json({})))(method));
    if (url.startsWith('/api/transactions')) return Promise.resolve(json(DATA));
    return Promise.reject(new Error('unexpected url ' + url));
  });
  vi.stubGlobal('fetch', fn);
  return calls;
}

function renderScreen() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/transactions']}>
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

const rowEl = async (id: string) => (await screen.findByText('Row ' + id)).closest('tr') as HTMLElement;

async function openEditor(id: string): Promise<HTMLElement> {
  await userEvent.click(await screen.findByText('Row ' + id));
  const save = await screen.findByRole('button', { name: 'Save' });
  let el = save.parentElement;
  while (el && within(el).queryByLabelText('Subcategory') === null) el = el.parentElement;
  if (!el) throw new Error('no editor container around Save');
  return el;
}

const flat = (el: HTMLElement) => (el.textContent ?? '').replace(/\s+/g, ' ');
const optionTexts = (sel: HTMLElement) => listOptions(userEvent, sel);
const FIVE = ['transactions', 'cycle', 'months', 'plan', 'accounts'];

describe('MF-31/T5 Transactions category editor', () => {
  it('3: an editable row has an "Edit category" button; a non-editable row has none and opens nothing', async () => {
    stubFetch();
    renderScreen();
    const editable = await rowEl('tx-1');
    expect(within(editable).getByRole('button', { name: 'Edit category' })).toBeInTheDocument();
    const locked = await rowEl('tx-3');
    expect(within(locked).queryByRole('button', { name: 'Edit category' })).toBeNull();
    await userEvent.click(within(locked).getByText('Row tx-3'));
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull();
    expect(screen.queryByText('Change history')).toBeNull();
  });

  it('4: clicking an editable row opens the editor with its category and subcategory, Save disabled, empty history text', async () => {
    stubFetch({ history: [] });
    renderScreen();
    const editor = await openEditor('tx-1');
    expect(within(editor).getByLabelText('Category')).toHaveTextContent(/^\s*Food\s*$/);
    expect(within(editor).getByLabelText('Subcategory')).toHaveTextContent(/^\s*Groceries\s*$/);
    expect(within(editor).getByRole('button', { name: 'Save' })).toBeDisabled();
    expect(within(editor).getByText('Change history')).toBeInTheDocument();
    expect(await within(editor).findByText(EMPTY)).toBeInTheDocument();
    expect(within(editor).queryByRole('button', { name: 'Undo' })).toBeNull();
  });

  it('5: Category options come from getCategories; changing it resets Subcategory to "none" and limits the options', async () => {
    stubFetch();
    renderScreen();
    const editor = await openEditor('tx-1');
    const category = within(editor).getByLabelText('Category');
    expect((await optionTexts(category)).slice().sort()).toEqual(['Food', 'Fun', 'Pets']);
    expect((await optionTexts(within(editor).getByLabelText('Subcategory'))).slice().sort()).toEqual(['Bakery', 'Groceries', 'none']);
    await pickOption(userEvent, category, 'Fun');
    const sub = within(editor).getByLabelText('Subcategory');
    expect(sub).toHaveTextContent(/^\s*none\s*$/);
    expect((await optionTexts(sub)).slice().sort()).toEqual(['Cinema', 'Games', 'none']);
    expect(within(editor).getByRole('button', { name: 'Save' })).toBeEnabled();
  });

  it('6: Save sends PUT with the token, invalidates the five queries and closes the editor; a ruled row shows "Edited"', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubFetch();
    const { invalidated } = renderScreen();
    expect(within(await rowEl('tx-2')).getByText('Edited')).toBeInTheDocument();
    expect(within(await rowEl('tx-1')).queryByText('Edited')).toBeNull();
    const editor = await openEditor('tx-1');
    await pickOption(userEvent, within(editor).getByLabelText('Category'), 'Fun');
    await pickOption(userEvent, within(editor).getByLabelText('Subcategory'), 'Cinema');
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    const put = calls.find((c) => c.method === 'PUT') as Call;
    expect(put.url).toBe('/api/transactions/tx-1/category');
    expect(put.headers.authorization).toBe('Bearer tok-1');
    expect(put.body).toEqual({ category: 'Fun', subcategory: 'Cinema' });
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Save' })).toBeNull());
  });

  it('7: after a save the toast shows Undo; Undo sends DELETE with the token and invalidates the five queries; history lines render old → new', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubFetch({ history: HISTORY });
    const { invalidated, reset } = renderScreen();
    const editor = await openEditor('tx-2');
    await waitFor(() => expect(flat(editor)).toMatch(/2099-01-04\D+10:30\s+Eating out\s+Food\s+Groceries/));
    expect(flat(editor)).toMatch(/2099-01-03\D+09:15\s+Food\s+Groceries\s+Fun\s+Cinema/);
    expect(flat(editor)).not.toMatch(/[›→]/); // T8/C22: the glyphs are svg
    expect(within(editor).queryByRole('button', { name: 'Undo' })).toBeNull(); // T7c 6d: Undo lives in the toast
    await pickOption(userEvent, within(editor).getByLabelText('Category'), 'Fun');
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    const undo = within(await screen.findByRole('status')).getByRole('button', { name: 'Undo' });
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
    reset(); // the Undo refresh is counted on its own
    await userEvent.click(undo);
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true));
    const del = calls.find((c) => c.method === 'DELETE') as Call;
    expect(del.url).toBe('/api/transactions/tx-2/category');
    expect(del.headers.authorization).toBe('Bearer tok-1');
    await waitFor(() => expect(invalidated()).toEqual(new Set(FIVE)));
  });

  it('8a: a 401 from Save clears the write token and asks for it again through the token field', async () => {
    localStorage.setItem(TOKEN_KEY, 'bad');
    const calls = stubFetch({ write: () => json({ detail: 'write token missing or wrong' }, 401) });
    renderScreen();
    const editor = await openEditor('tx-1');
    await pickOption(userEvent, within(editor).getByLabelText('Category'), 'Fun');
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    await waitFor(() => expect(localStorage.getItem(TOKEN_KEY)).toBeNull());
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
  });

  it('8b: a 401 from Undo clears the write token', async () => {
    localStorage.setItem(TOKEN_KEY, 'bad');
    const calls = stubFetch({ history: HISTORY, write: (m) => (m === 'DELETE' ? json({ detail: 'write token missing or wrong' }, 401) : json({})) });
    renderScreen();
    const editor = await openEditor('tx-2');
    await pickOption(userEvent, within(editor).getByLabelText('Category'), 'Fun');
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    await userEvent.click(within(await screen.findByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true));
    await waitFor(() => expect(localStorage.getItem(TOKEN_KEY)).toBeNull());
  });

  it('8c: with no token the editor shows the Write token field and Save sends nothing', async () => {
    const calls = stubFetch();
    renderScreen();
    const editor = await openEditor('tx-1');
    expect(within(editor).getByLabelText('Write token')).toBeInTheDocument();
    expect(within(editor).getByRole('button', { name: 'Keep token' })).toBeInTheDocument();
    await pickOption(userEvent, within(editor).getByLabelText('Category'), 'Fun');
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    expect(calls.some((c) => c.method === 'PUT')).toBe(false);
  });
});
