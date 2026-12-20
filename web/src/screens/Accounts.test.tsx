import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AccountsScreen as AccountsData, TransferRow } from '../api';
import { AccountsScreen } from './Accounts';

// MF-36/T3 (red). Labels from the approved board "Accounts": title "Accounts"; sections "Cash in hand",
// "People who owe me", "Record a transfer", "Transfers"; radios "Lent in cash" / "Paid back in cash";
// fields "Person", "Amount UAH", "Date", "Note"; buttons "Record transfer" and "Undo".
// Undo asks through the kit modal (role=dialog "Undo transfer" in .modal-backdrop), not window.confirm.

const TOKEN_KEY = 'mf-write-token';
const MSG = 'repaid 300.00 is more than Chris owes (0.00 before this row)';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

// debts deliberately unsorted
const ACCOUNTS: AccountsData = {
  cash: { id: 'cash-1', name: 'Cash', currency: 'UAH', balance: '1250.00' },
  debts: [
    { id: 'p-bella', name: 'Bella', currency: 'UAH', balance: '2400.00' },
    { id: 'p-chris', name: 'Chris', currency: 'UAH', balance: '0.00' },
    { id: 'p-alex', name: 'Alex', currency: 'UAH', balance: '800.00' },
  ],
};

const tr = (id: string, date: string, over: Partial<TransferRow> = {}): TransferRow => ({
  id,
  date,
  from_account: 'cash-1',
  to_account: 'p-alex',
  from_name: 'Cash',
  to_name: 'Alex',
  amount: '100.00',
  currency: 'UAH',
  note: null,
  created_at: date + 'T10:00:00',
  ...over,
});

// out of order on purpose
const TRANSFERS: TransferRow[] = [
  tr('t-mid', '2099-01-05', { to_name: 'Bella', to_account: 'p-bella', amount: '222.00' }),
  tr('t-old', '2099-01-01', { amount: '111.00' }),
  tr('t-new', '2099-01-09', { amount: '333.00' }),
];

interface Call {
  url: string;
  method: string;
  body: unknown;
  auth: string | null;
}

function stubApi(opts: { post?: () => Response; accounts?: AccountsData; transfers?: TransferRow[] } = {}) {
  const calls: Call[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      const headers = (init?.headers ?? {}) as Record<string, string>;
      calls.push({
        url,
        method,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
        auth: headers.authorization ?? null,
      });
      if (url.startsWith('/api/accounts')) return Promise.resolve(json(opts.accounts ?? ACCOUNTS));
      if (method === 'GET' && url.startsWith('/api/transfers')) return Promise.resolve(json(opts.transfers ?? TRANSFERS));
      if (method === 'POST' && url.startsWith('/api/transfers')) return Promise.resolve(opts.post ? opts.post() : json(tr('t-x', '2099-01-10'), 201));
      if (method === 'DELETE' && url.startsWith('/api/transfers/')) return Promise.resolve(new Response(null, { status: 204 }));
      return Promise.reject(new Error('unexpected url ' + url));
    }),
  );
  return calls;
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
  const invalidated = () =>
    new Set(invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] } | undefined)?.queryKey?.[0]));
  return { invalidated };
}

const today = () => {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};

beforeEach(() => {
  localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('Accounts page: balances', () => {
  it('shows the title, the cash name and balance', async () => {
    stubApi();
    renderScreen();
    expect(await screen.findByRole('heading', { level: 1, name: 'Accounts' })).toBeInTheDocument();
    expect(await screen.findByText('Cash in hand')).toBeInTheDocument();
    expect(await screen.findByText(/1\s?250\.00|1,250\.00/)).toBeInTheDocument();
  });

  it('lists the debt accounts sorted by name, each with its balance', async () => {
    stubApi();
    renderScreen();
    expect(await screen.findByText('People who owe me')).toBeInTheDocument();
    const items = await screen.findAllByTestId('debt-account');
    expect(items.map((i) => within(i).getByText(/^(Alex|Bella|Chris)$/).textContent)).toEqual(['Alex', 'Bella', 'Chris']);
    expect(items[0]).toHaveTextContent(/800\.00/);
    expect(items[1]).toHaveTextContent(/2[\s,]?400\.00/);
    expect(items[2]).toHaveTextContent(/0\.00/);
  });
});

describe('Accounts page: record a transfer', () => {
  async function fill(person: string, amount: string, note?: string) {
    await screen.findByText('Record a transfer');
    await userEvent.click(await screen.findByRole('combobox', { name: 'Person' }));
    await userEvent.click(await screen.findByRole('option', { name: person }));
    await userEvent.type(screen.getByLabelText('Amount UAH'), amount);
    if (note) await userEvent.type(screen.getByLabelText('Note'), note);
  }
  const posts = (calls: Call[]) => calls.filter((c) => c.method === 'POST');

  it('"Lent in cash" posts from the cash id to the person id; amount and note as typed', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubApi();
    renderScreen();
    await screen.findByText('Record a transfer');
    await userEvent.click(await screen.findByLabelText('Lent in cash'));
    await fill('Alex', '300.00', 'for rent');
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    const p = posts(calls)[0];
    expect(p.url).toBe('/api/transfers');
    expect(p.auth).toBe('Bearer tok-1');
    expect(p.body).toEqual({ date: today(), from_account: 'cash-1', to_account: 'p-alex', amount: '300.00', note: 'for rent' });
  });

  it('"Paid back in cash" posts from the person id to the cash id', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubApi();
    renderScreen();
    await screen.findByText('Record a transfer');
    await userEvent.click(await screen.findByLabelText('Paid back in cash'));
    await fill('Bella', '50.00');
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(posts(calls)[0].body).toMatchObject({ from_account: 'p-bella', to_account: 'cash-1', amount: '50.00' });
  });

  it('the date field defaults to today', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    stubApi();
    renderScreen();
    expect(await screen.findByLabelText('Date')).toHaveValue(today());
  });

  it('after a 201 it invalidates accounts, transfers, cycle, months and transactions', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubApi();
    const { invalidated } = renderScreen();
    await screen.findByText('Record a transfer');
    await userEvent.click(await screen.findByLabelText('Lent in cash'));
    await fill('Alex', '300.00');
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    await waitFor(() => {
      for (const k of ['accounts', 'transfers', 'cycle', 'months', 'transactions']) expect(invalidated().has(k), k).toBe(true);
    });
  });

  it('a 409 shows the server message next to the form and invalidates nothing', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubApi({ post: () => json({ detail: MSG }, 409) });
    const { invalidated } = renderScreen();
    await screen.findByText('Record a transfer');
    await userEvent.click(await screen.findByLabelText('Paid back in cash'));
    await fill('Chris', '300.00');
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(await screen.findByText(MSG)).toBeInTheDocument();
    expect(invalidated().size).toBe(0);
  });
});

describe('Accounts page: transfers list and Undo', () => {
  it('lists transfers newest first, each with an Undo button', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    stubApi();
    renderScreen();
    expect(await screen.findByRole('heading', { name: 'Transfers' })).toBeInTheDocument();
    const rows = await screen.findAllByTestId('transfer-row');
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent('333.00');
    expect(rows[1]).toHaveTextContent('222.00');
    expect(rows[2]).toHaveTextContent('111.00');
    for (const r of rows) expect(within(r).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
  });

  const dialog = () => screen.queryByRole('dialog', { name: 'Undo transfer' });

  it('Undo opens the kit modal "Undo transfer" with Cancel and Undo; no DELETE yet', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubApi();
    renderScreen();
    const rows = await screen.findAllByTestId('transfer-row');
    await userEvent.click(within(rows[1]).getByRole('button', { name: 'Undo' }));
    const d = dialog();
    expect(d).not.toBeNull();
    expect(d).toHaveAttribute('aria-modal', 'true');
    expect(d!.closest('.modal-backdrop')).not.toBeNull();
    expect(within(d!).getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(within(d!).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(0);
  });

  it("the dialog's Undo sends DELETE for that row's id once and closes the dialog", async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubApi();
    renderScreen();
    const rows = await screen.findAllByTestId('transfer-row');
    await userEvent.click(within(rows[1]).getByRole('button', { name: 'Undo' }));
    const d = dialog();
    expect(d).not.toBeNull();
    await userEvent.click(within(d!).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(1));
    const del = calls.filter((c) => c.method === 'DELETE')[0];
    expect(del.url).toBe('/api/transfers/t-mid');
    expect(del.auth).toBe('Bearer tok-1');
    await waitFor(() => expect(dialog()).toBeNull());
  });

  it('Cancel closes the dialog and sends nothing', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    const calls = stubApi();
    renderScreen();
    const rows = await screen.findAllByTestId('transfer-row');
    await userEvent.click(within(rows[0]).getByRole('button', { name: 'Undo' }));
    const d = dialog();
    expect(d).not.toBeNull();
    await userEvent.click(within(d!).getByRole('button', { name: 'Cancel' }));
    expect(dialog()).toBeNull();
    expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(0);
  });
});

describe('Accounts page: no write token', () => {
  it('shows balances and the list, but no form and no Undo', async () => {
    const calls = stubApi();
    const { container } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/accounts']}>
          <AccountsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText('Cash in hand')).toBeInTheDocument();
    expect(await screen.findAllByTestId('debt-account')).toHaveLength(3);
    expect(await screen.findAllByTestId('transfer-row')).toHaveLength(3);
    expect(screen.queryByText('Record a transfer')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Record transfer' })).toBeNull();
    expect(screen.queryAllByRole('button', { name: 'Undo' })).toHaveLength(0);
    expect(container.querySelector('form')).toBeNull();
    expect(calls.some((c) => c.method !== 'GET')).toBe(false);
  });
});

describe('Accounts page: kit select', () => {
  it('source uses no native <select', () => {
    const src: string = readFileSync('src/screens/Accounts.tsx', 'utf8');
    expect(src).not.toContain('<select');
  });
});
