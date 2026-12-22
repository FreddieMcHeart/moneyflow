import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AccountRow, AccountsScreen as AccountsData, TransferRow } from '../api';
import accountsMock from '../mocks/accounts.json';
import { AccountsScreen } from './Accounts';

// MF-36/T3 (red). Labels from the approved board "Accounts": title "Accounts"; sections "Cash in hand",
// "People who owe me", "Record a transfer", "Transfers"; radios "Lent in cash" / "Paid back in cash";
// fields "Person", "Amount UAH", "Date", "Note"; buttons "Record transfer" and "Undo".
// Undo asks through the kit modal (role=dialog "Undo transfer" in .modal-backdrop), not window.confirm.

const TOKEN_KEY = 'mf-write-token';
const MSG = 'repaid 300.00 is more than Chris owes (0.00 before this row)';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

const READ = '2026-12-19T18:05:00Z';

const row = (id: string, name: string, kind: AccountRow['kind'], over: Partial<AccountRow> = {}): AccountRow => ({
  id,
  name,
  kind,
  owner: 'Sam',
  currency: 'UAH',
  balance: '0.00',
  balance_uah: '0.00',
  read_at: null,
  stale: false,
  ...over,
});
const uahRow = (id: string, name: string, kind: AccountRow['kind'], value: string, over: Partial<AccountRow> = {}) =>
  row(id, name, kind, { balance: value, balance_uah: value, ...over });
const bank = (id: string, name: string, value: string, over: Partial<AccountRow> = {}) =>
  uahRow(id, name, 'bank', value, { read_at: READ, ...over });

const CASH = uahRow('cash-1', 'Cash', 'cash', '1250.00');
// debts deliberately unsorted
const DEBTS = [
  uahRow('p-bella', 'Bella', 'debt', '2400.00'),
  uahRow('p-chris', 'Chris', 'debt', '0.00'),
  uahRow('p-alex', 'Alex', 'debt', '800.00'),
];
const BANKS = [
  bank('b-main', 'Main card', '12500.00'),
  bank('b-every', 'Everyday card', '-3200.00'),
  bank('b-usd', 'Dollar card', '985.00', { currency: 'USD', balance_uah: '44325.00' }),
  bank('b-kate', "Kate's card", '2100.00', { owner: 'Kate', read_at: '2026-12-12T07:10:00Z', stale: true }),
  row('b-other', 'Other bank', 'bank', { balance: null, balance_uah: null }),
];

const TOTAL: AccountsData['total'] = {
  amount: '60575.00',
  currency: 'UAH',
  rates: [{ currency: 'USD', rate: '45.0000', date: '2026-12-19' }],
  by_kind: [
    { kind: 'bank', amount: '56125.00' },
    { kind: 'cash', amount: '1250.00' },
    { kind: 'debt', amount: '3200.00' },
  ],
  left_out: ['b-other'],
};

const ACCOUNTS: AccountsData = { total: TOTAL, accounts: [...BANKS, CASH, ...DEBTS] };

const data = (accounts: AccountRow[] = ACCOUNTS.accounts, total: Partial<AccountsData['total']> = {}): AccountsData => ({
  total: { ...TOTAL, ...total },
  accounts,
});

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
  vi.stubEnv('TZ', 'Europe/Kyiv');
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('Accounts page: balances', () => {
  it('shows the title, the cash name and balance', async () => {
    stubApi();
    renderScreen();
    expect(await screen.findByRole('heading', { level: 1, name: 'Accounts' })).toBeInTheDocument();
    const name = await screen.findByText('Cash in hand');
    const cashRow = name.closest('[data-testid="cash-account"]');
    expect(cashRow, 'cash-account row').not.toBeNull();
    expect(cashRow).toHaveTextContent(/1\s?250\.00/);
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

// MF-39/T3 (red). Amounts are compared on textContent: the default text matchers would turn U+202F into a space.
const S = String.fromCodePoint(0x202f);
const MINUS = String.fromCodePoint(0x2212);
const uahText = (int: string) => int.replace(/ /g, S) + '.00 ₴';

async function show(accounts: AccountsData = ACCOUNTS) {
  stubApi({ accounts });
  renderScreen();
  await screen.findAllByTestId('transfer-row');
}

function region(name: string): HTMLElement {
  const found = screen.queryByRole('region', { name });
  expect(found, 'region ' + name).not.toBeNull();
  return found!;
}

function bankRow(name: string): HTMLElement {
  const found = screen.queryAllByTestId('bank-account').filter((r) => r.textContent?.includes(name));
  expect(found, 'bank row ' + name).toHaveLength(1);
  return found[0];
}

const byTestId = (id: string): HTMLElement => {
  const found = screen.queryByTestId(id);
  expect(found, id).not.toBeNull();
  return found!;
};

const leaves = (el: HTMLElement): string[] =>
  Array.from(el.querySelectorAll('*'))
    .filter((e) => e.children.length === 0)
    .map((e) => e.textContent ?? '');

const tiles = (): string[] => screen.queryAllByTestId('total-tile').map((t) => t.textContent ?? '');

function expectTiles(bankSum: string, cashSum: string, debtSum: string) {
  const got = tiles();
  expect(got).toHaveLength(3);
  expect(got[0]).toContain('Bank accounts');
  expect(got[0]).toContain(bankSum);
  expect(got[1]).toContain('Cash');
  expect(got[1]).toContain(cashSum);
  expect(got[2]).toContain('Owed to me');
  expect(got[2]).toContain(debtSum);
}

const noteText = () => byTestId('total-note').textContent;
const TAIL = 'Budget accounts only. Investments are not in it yet.';

describe('Accounts page: header and sections', () => {
  it('has the new subtitle', async () => {
    await show();
    expect(screen.queryByText('What I have and what people owe me'), 'subtitle').not.toBeNull();
  });

  it('draws Total, Bank accounts, Cash, People, the form and the list in that order', async () => {
    localStorage.setItem(TOKEN_KEY, 'tok-1');
    await show();
    const names = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);
    expect(names).toEqual(['Total', 'Bank accounts', 'Cash', 'People who owe me', 'Record a transfer', 'Transfers']);
  });
});

describe('Accounts page: total card', () => {
  it('shows the total amount from the response', async () => {
    await show();
    expect(leaves(region('Total'))).toContain(uahText('60 575'));
  });

  it('shows the three tiles from by_kind', async () => {
    await show();
    region('Total');
    expectTiles(uahText('56 125'), uahText('1 250'), uahText('3 200'));
  });

  it('shows 0.00 in the tile of a kind that by_kind lacks', async () => {
    await show(data(ACCOUNTS.accounts, { by_kind: [{ kind: 'cash', amount: '1250.00' }] }));
    expectTiles('0.00 ₴', uahText('1 250'), '0.00 ₴');
  });

  it('note: rate, the two fixed sentences and the names left out', async () => {
    await show();
    expect(noteText()).toBe('USD at 45.0000, NBU rate of 19 Dec. ' + TAIL + ' Not counted: Other bank.');
  });

  it('note: one sentence per rate, names joined with a comma, investment rows named too', async () => {
    const fund = row('i-fund', 'Fund', 'investment', { balance: null, balance_uah: null });
    await show(
      data([...ACCOUNTS.accounts, fund], {
        rates: [
          { currency: 'USD', rate: '45.0000', date: '2026-12-19' },
          { currency: 'EUR', rate: '48.5000', date: '2026-12-05' },
        ],
        left_out: ['b-other', 'i-fund'],
      }),
    );
    expect(noteText()).toBe(
      'USD at 45.0000, NBU rate of 19 Dec. EUR at 48.5000, NBU rate of 5 Dec. ' + TAIL + ' Not counted: Other bank, Fund.',
    );
  });

  it('note: no rates and nothing left out leaves the two fixed sentences', async () => {
    await show(data(ACCOUNTS.accounts, { rates: [], left_out: [] }));
    expect(noteText()).toBe(TAIL);
  });

  it('note: the rate day does not move in a time zone west of UTC', async () => {
    vi.stubEnv('TZ', 'America/New_York');
    await show();
    expect(noteText()).toContain('NBU rate of 19 Dec.');
  });
});

describe('Accounts page: sums come from the response', () => {
  it('total, tiles and section subtotals follow total, not the rows', async () => {
    await show(
      data(ACCOUNTS.accounts, {
        amount: '111.00',
        by_kind: [
          { kind: 'bank', amount: '999999.00' },
          { kind: 'cash', amount: '777.00' },
          { kind: 'debt', amount: '555.00' },
        ],
      }),
    );
    expect(leaves(region('Total'))).toContain('111.00 ₴');
    expectTiles(uahText('999 999'), '777.00 ₴', '555.00 ₴');
    expect(leaves(region('Bank accounts'))).toContain(uahText('999 999'));
    expect(leaves(region('Cash'))).toContain('777.00 ₴');
    expect(leaves(region('People who owe me'))).toContain('555.00 ₴');
  });
});

describe('Accounts page: bank rows', () => {
  it('has the count chip and one row per bank account', async () => {
    await show();
    const r = region('Bank accounts');
    expect(r.querySelector('.chip-count')?.textContent).toBe('5');
    expect(within(r).queryAllByTestId('bank-account')).toHaveLength(5);
  });

  it('known: name, owner with the read time, balance, no second line', async () => {
    await show();
    const r = bankRow('Main card');
    expect(r.textContent).toContain('Sam · read 19 Dec, 20:05');
    expect(leaves(r)).toContain(uahText('12 500'));
    expect(r.textContent).not.toContain('≈');
    expect(r.textContent).not.toContain('not in the total');
    expect(r.querySelector('.acct-over')).toBeNull();
    expect(r.querySelector('.chip')).toBeNull();
  });

  it('negative: the amount has U+2212 and the class acct-over', async () => {
    await show();
    expect(bankRow('Everyday card').querySelector('.acct-over')?.textContent).toBe(MINUS + uahText('3 200'));
  });

  it('USD with a value: the balance in USD and the hryvnia line under it', async () => {
    await show();
    const r = bankRow('Dollar card');
    expect(leaves(r)).toContain('$985.00');
    expect(leaves(r)).toContain('≈ ' + uahText('44 325'));
  });

  it('USD with no rate: the balance and "no rate, not in the total"', async () => {
    await show(data([bank('b-usd', 'Dollar card', '985.00', { currency: 'USD', balance_uah: null }), CASH, ...DEBTS]));
    const r = bankRow('Dollar card');
    expect(leaves(r)).toContain('$985.00');
    expect(leaves(r)).toContain('no rate, not in the total');
    expect(r.textContent).not.toContain('≈');
  });

  it('not known: "No balance", "not in the total", only the owner under the name, never 0', async () => {
    await show();
    const r = bankRow('Other bank');
    expect(leaves(r)).toContain('No balance');
    expect(leaves(r)).toContain('not in the total');
    expect(leaves(r)).toContain('Sam');
    expect(r.textContent).not.toContain('read');
    expect(r.textContent).not.toContain('0');
  });

  it('stale: the chip "old" next to the name, the old time stays', async () => {
    await show();
    const r = bankRow("Kate's card");
    const chip = r.querySelector('.chip.chip-over');
    expect(chip?.textContent).toBe('old');
    expect(chip?.parentElement?.textContent).toContain("Kate's card");
    expect(r.textContent).toContain('Kate · read 12 Dec, 09:10');
    expect(leaves(r)).toContain(uahText('2 100'));
  });

  it('read time: the local day when it differs from the UTC day, 24 h, day without a leading zero', async () => {
    await show(data([bank('b-late', 'Late card', '1.00', { read_at: '2026-12-04T22:30:00Z' }), CASH, ...DEBTS]));
    expect(bankRow('Late card').textContent).toContain('Sam · read 5 Dec, 00:30');
  });

  it('read time follows the browser time zone', async () => {
    vi.stubEnv('TZ', 'America/New_York');
    await show();
    expect(bankRow('Main card').textContent).toContain('Sam · read 19 Dec, 13:05');
  });

  it('investment rows are not drawn', async () => {
    const fund = uahRow('i-fund', 'Fund', 'investment', '5000.00');
    await show(data([...ACCOUNTS.accounts, fund]));
    expect(screen.queryAllByTestId('bank-account')).toHaveLength(5);
    expect(document.body.textContent).not.toContain('Fund');
  });
});

describe('Accounts page: cash', () => {
  it('one row "Cash in hand" with the balance, under the heading "Cash" with the subtotal', async () => {
    await show();
    const r = region('Cash');
    const cash = byTestId('cash-account');
    expect(leaves(cash)).toContain('Cash in hand');
    expect(leaves(cash)).toContain(uahText('1 250'));
    expect(leaves(r).filter((t) => t === uahText('1 250'))).toHaveLength(2);
    expect(screen.queryByRole('heading', { name: 'Cash in hand' })).toBeNull();
  });

  it('shows a dash when there is no cash account', async () => {
    await show(data([...BANKS, ...DEBTS], { by_kind: [{ kind: 'bank', amount: '56125.00' }] }));
    expect(leaves(region('Cash'))).toContain('—');
  });
});

describe('Accounts page: zero amounts', () => {
  it('a debt of 0.00 is muted, an open debt is not', async () => {
    await show();
    const amounts = screen.getAllByTestId('debt-account').map((r) => r.querySelector('.acct-amount'));
    expect(amounts.map((a) => a?.classList.contains('acct-muted'))).toEqual([false, false, true]); // Alex, Bella, Chris
  });

  it('a bank balance of -0.00 is not drawn as overdrawn', async () => {
    await show(data([bank('b-zero', 'Zero card', '-0.00'), CASH, ...DEBTS]));
    const found = screen.getByTestId('bank-account');
    expect(found.textContent).toContain(uahText('0'));
    expect(found.querySelector('.acct-over')).toBeNull();
  });
});

describe('Accounts mock', () => {
  const mock = accountsMock as unknown as AccountsData;
  const cents = (v: string) => Math.round(Number(v) * 100);
  const sum = (rows: AccountRow[]) => rows.reduce((s, r) => s + (r.balance_uah === null ? 0 : cents(r.balance_uah)), 0);

  it('total and by_kind are the sums of balance_uah, left_out are the rows without one', () => {
    expect(cents(mock.total.amount)).toBe(sum(mock.accounts));
    expect(mock.total.by_kind.map((k) => k.kind)).toEqual(['bank', 'cash', 'debt']);
    for (const k of mock.total.by_kind) expect(cents(k.amount), k.kind).toBe(sum(mock.accounts.filter((r) => r.kind === k.kind)));
    expect(mock.total.left_out).toEqual(mock.accounts.filter((r) => r.balance_uah === null).map((r) => r.id));
  });
});
