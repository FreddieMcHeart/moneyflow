import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { allStale } from '../test/allStale';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AccountRow, AccountsScreen as AccountsData, TransferRow } from '../api';
import accountsMock from '../mocks/accounts.json';
import { approx, balance, setBaseCurrency, uahExact } from '../format';
import { at, doneLoad, noBank } from '../test/bankLoad';
import { stubMedia } from '../test/salary';
import { AccountsScreen } from './Accounts';
import { WITH_DEBTS_KEY } from '../withDebts';

// MF-36/T3 (red). Labels from the approved board "Accounts": title "Accounts"; sections "Cash in hand",
// "People who owe me", "Record a transfer", "Transfers"; radios "Lent in cash" / "Paid back in cash";
// fields "Person", "Amount UAH", "Date", "Note"; buttons "Record transfer" and "Undo".
// Undo asks through the kit modal (role=dialog "Undo transfer" in .modal-backdrop), not window.confirm.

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
  available: null,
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

function stubApi(opts: { post?: () => Response | Promise<Response>; accounts?: AccountsData; transfers?: TransferRow[]; bank?: () => Response | Promise<Response> } = {}) {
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
      if (method === 'GET' && url === '/api/cash-edits') return Promise.resolve(json([]));
      if (url === '/api/bank-load') return Promise.resolve(opts.bank ? opts.bank() : noBank());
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
  return { invalidated, allStale: () => allStale(invalidate) };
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
    const calls = stubApi();
    renderScreen();
    await screen.findByText('Record a transfer');
    await userEvent.click(await screen.findByLabelText('Lent in cash'));
    await fill('Alex', '300.00', 'for rent');
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    const p = posts(calls)[0];
    expect(p.url).toBe('/api/transfers');
    expect(p.auth).toBeNull();
    expect(p.body).toEqual({ date: today(), from_account: 'cash-1', to_account: 'p-alex', amount: '300.00', note: 'for rent' });
  });

  it.each([
    ['a normal space', ' '],
    ['U+00A0', String.fromCodePoint(0xa0)],
    ['U+202F', String.fromCodePoint(0x202f)],
  ])('posts an amount typed with %s inside as a plain number', async (_name, space) => {
    const calls = stubApi();
    renderScreen();
    await fill('Alex', '1' + space + '234,5');
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(posts(calls)[0].body).toMatchObject({ amount: '1234.5' });
  });

  it('"Paid back in cash" posts from the person id to the cash id', async () => {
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
    stubApi();
    renderScreen();
    expect(await screen.findByLabelText('Date')).toHaveValue(today());
  });

  it('after a 201 it invalidates accounts, transfers, cycle, months and transactions', async () => {
    const calls = stubApi();
    const view = renderScreen();
    await screen.findByText('Record a transfer');
    await userEvent.click(await screen.findByLabelText('Lent in cash'));
    await fill('Alex', '300.00');
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    await waitFor(() => expect(view.allStale()).toBe(true));
  });

  it('a 409 shows the server message next to the form and invalidates nothing', async () => {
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
    expect(del.auth).toBeNull();
    await waitFor(() => expect(dialog()).toBeNull());
  });

  it('Cancel closes the dialog and sends nothing', async () => {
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

function expectTiles(bankSum: string, cashSum: string, investSum: string, debtSum: string) {
  const got = tiles();
  expect(got).toHaveLength(4);
  expect(got[0]).toContain('Bank accounts');
  expect(got[0]).toContain(bankSum);
  expect(got[1]).toContain('Cash');
  expect(got[1]).toContain(cashSum);
  expect(got[2]).toContain('Investments');
  expect(got[2]).toContain(investSum);
  expect(got[3]).toContain('Owed to me');
  expect(got[3]).toContain(debtSum);
}

const noteText = () => byTestId('total-note').textContent;
const TAIL = 'Budget accounts only. Investments are counted at money put in, not at market value.';

describe('Accounts page: header and sections', () => {
  it('has the new subtitle', async () => {
    await show();
    expect(screen.queryByText('What I have and what people owe me'), 'subtitle').not.toBeNull();
  });

  it('draws Total, Bank accounts, Cash, People, the form and the list in that order', async () => {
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

  it('t3 total card: four tiles in order, from by_kind', async () => {
    await show(data(ACCOUNTS.accounts, { by_kind: [...TOTAL.by_kind, { kind: 'investment', amount: '18000.00' }] }));
    region('Total');
    expectTiles(uahText('56 125'), uahText('1 250'), uahText('18 000'), uahText('3 200'));
  });

  it('shows 0.00 in the tile of a kind that by_kind lacks', async () => {
    await show(data(ACCOUNTS.accounts, { by_kind: [{ kind: 'cash', amount: '1250.00' }] }));
    expectTiles('0.00 ₴', uahText('1 250'), '0.00 ₴', '0.00 ₴');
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
          { kind: 'investment', amount: '333.00' },
        ],
      }),
    );
    expect(leaves(region('Total'))).toContain('111.00 ₴');
    expectTiles(uahText('999 999'), '777.00 ₴', '333.00 ₴', '555.00 ₴');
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

  it('t3 investment rows are not bank rows, they have their own row', async () => {
    const fund = uahRow('i-fund', 'Fund', 'investment', '5000.00');
    await show(data([...ACCOUNTS.accounts, fund]));
    expect(screen.queryAllByTestId('bank-account')).toHaveLength(5);
    expect(screen.queryAllByTestId('investment-account')).toHaveLength(1);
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
    expect(mock.total.by_kind.map((k) => k.kind)).toEqual(['bank', 'cash', 'investment', 'debt']);
    for (const k of mock.total.by_kind) expect(cents(k.amount), k.kind).toBe(sum(mock.accounts.filter((r) => r.kind === k.kind)));
    expect(mock.total.left_out).toEqual(mock.accounts.filter((r) => r.balance_uah === null).map((r) => r.id));
  });
});

// MF-40/T3 (red). Investment accounts: tile, section, rows, warning, form and list.
const squeeze = (s: string | null | undefined) => (s ?? '').replace(/\s/g, '');

const inv = (
  id: string,
  name: string,
  value: string,
  over: Partial<NonNullable<AccountRow['investment']>> = {},
): AccountRow =>
  uahRow(id, name, 'investment', value, {
    investment: { opening: '5000.00', contributed: '25000.00', withdrawn: '12000.00', over_withdrawn: '0.00', ...over },
  });

// deliberately unsorted
const INVESTMENTS = [inv('i-fund', 'Fund', '18000.00'), inv('i-bonds', 'Bonds', '700.00', { opening: '0.00' })];

const withInvestments = (rows: AccountRow[] = INVESTMENTS): AccountsData =>
  data([...ACCOUNTS.accounts, ...rows], { by_kind: [...TOTAL.by_kind, { kind: 'investment', amount: '18700.00' }] });

const invTransfer = (id: string, date: string, over: Partial<TransferRow> = {}) =>
  tr(id, date, { to_account: 'i-fund', to_name: 'Fund', amount: '2000.00', ...over });

describe('Accounts page: t3 investments section', () => {
  it('t3 section: between Cash and People, subtotal from by_kind, with its note', async () => {
    await show(withInvestments());
    const names = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);
    expect(names).toEqual(['Total', 'Bank accounts', 'Cash', 'Investments', 'People who owe me', 'Record a transfer', 'Transfers']);
    const r = region('Investments');
    expect(r.getAttribute('aria-labelledby')).toBe('acct-invest');
    expect(leaves(r)).toContain(uahText('18 700'));
    expect(leaves(r)).toContain('Money put in minus money taken out, not market value');
  });

  it('t3 section: the subtotal is the figure from by_kind, not a sum of the rows', async () => {
    await show(data([...ACCOUNTS.accounts, ...INVESTMENTS], { by_kind: [...TOTAL.by_kind, { kind: 'investment', amount: '333.00' }] }));
    expect(leaves(region('Investments'))).toContain(uahText('333'));
  });

  it('t3 section: not drawn with no investment account, the tile stays with 0.00', async () => {
    await show();
    expect(screen.queryByRole('region', { name: 'Investments' })).toBeNull();
    expectTiles(uahText('56 125'), uahText('1 250'), '0.00 ₴', uahText('3 200'));
  });

  it('t3 rows: sorted by name, with balance, opening and put in / taken out', async () => {
    await show(withInvestments());
    const rows = screen.queryAllByTestId('investment-account');
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toContain('Bonds');
    expect(rows[1].textContent).toContain('Fund');
    expect(leaves(rows[1])).toContain(uahText('18 000'));
    const fund = squeeze(rows[1].textContent);
    expect(fund).toContain(squeeze('5 000.00 added by hand'));
    expect(fund).toContain(squeeze('Put in 25 000.00 · taken out 12 000.00'));
  });

  it('t3 rows: no "added by hand" line when opening is 0', async () => {
    await show(withInvestments());
    const rows = screen.queryAllByTestId('investment-account');
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).not.toContain('added by hand');
  });

  it('t3 warning: over_withdrawn above 0 shows a status with the text', async () => {
    await show(withInvestments([inv('i-fund', 'Fund', '0.00', { withdrawn: '31250.00', over_withdrawn: '1250.00' })]));
    const warning = screen.queryByRole('status');
    expect(warning, 'warning').not.toBeNull();
    expect(squeeze(warning!.textContent)).toBe(
      squeeze(
        "Taken out 1 250.00 ₴ more than you put in. If a whole row is profit, mark it as Income on Transactions. Part of a row can't be marked yet.",
      ),
    );
  });

  it('t3 warning: absent when over_withdrawn is 0', async () => {
    await show(withInvestments());
    expect(screen.queryAllByTestId('investment-account')).toHaveLength(2);
    expect(screen.queryByRole('status')).toBeNull();
    expect(document.body.textContent).not.toContain('more than you put in');
  });
});

describe('Accounts page: t3 investment transfer form', () => {
  const posts = (calls: Call[]) => calls.filter((c) => c.method === 'POST');
  const group = (name: string) => screen.queryByRole('radiogroup', { name });

  async function open(opts: Parameters<typeof stubApi>[0] = {}) {
    const calls = stubApi({ accounts: withInvestments(), ...opts });
    renderScreen();
    await screen.findAllByTestId('transfer-row');
    return calls;
  }

  async function pickKind(name: 'Person' | 'Investment') {
    const kinds = group('Kind');
    expect(kinds, 'radiogroup Kind').not.toBeNull();
    await userEvent.click(within(kinds!).getByRole('radio', { name }));
  }

  const select = () => {
    const found = screen.queryByRole('combobox', { name: 'Investment' });
    expect(found, 'select Investment').not.toBeNull();
    return found!;
  };

  async function chooseFund() {
    await userEvent.click(select());
    await userEvent.click(await screen.findByRole('option', { name: 'Fund' }));
  }

  async function amountAndSubmit(amount: string) {
    await userEvent.type(screen.getByLabelText('Amount UAH'), amount);
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
  }

  it('t3 form kind: Person first and checked, then Investment', async () => {
    await open();
    const kinds = group('Kind');
    expect(kinds, 'radiogroup Kind').not.toBeNull();
    const radios = within(kinds!).getAllByRole('radio');
    expect(radios.map((r) => r.closest('label')?.textContent)).toEqual(['Person', 'Investment']);
    expect(radios[0]).toBeChecked();
  });

  it('t3 form kind: not drawn with no investment account', async () => {
    await open();
    expect(group('Kind'), 'with an investment account').not.toBeNull();
    cleanup();
    await open({ accounts: ACCOUNTS });
    expect(group('Kind'), 'with none').toBeNull();
  });

  it('t3 form direction: two options, put in checked, accounts listed by name', async () => {
    await open();
    await pickKind('Investment');
    const directions = group('Direction');
    expect(directions, 'radiogroup Direction').not.toBeNull();
    const radios = within(directions!).getAllByRole('radio');
    expect(radios.map((r) => r.closest('label')?.textContent)).toEqual(['Put in from cash', 'Taken out to cash']);
    expect(radios[0]).toBeChecked();
    await userEvent.click(select());
    expect((await screen.findAllByRole('option')).map((o) => o.textContent)).toEqual(['Bonds', 'Fund']);
  });

  it('t3 form put in: posts cash to the account', async () => {
    const calls = await open();
    await pickKind('Investment');
    await chooseFund();
    await amountAndSubmit('300.00');
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(posts(calls)[0].body).toEqual({ date: today(), from_account: 'cash-1', to_account: 'i-fund', amount: '300.00', note: null });
  });

  it('t3 form taken out: posts the account to cash', async () => {
    const calls = await open();
    await pickKind('Investment');
    await userEvent.click(screen.getByRole('radio', { name: 'Taken out to cash' }));
    await chooseFund();
    await amountAndSubmit('300.00');
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(posts(calls)[0].body).toMatchObject({ from_account: 'i-fund', to_account: 'cash-1', amount: '300.00' });
  });

  it('t3 form nothing chosen: "Choose an investment" and no POST', async () => {
    const calls = await open();
    await pickKind('Investment');
    await amountAndSubmit('300.00');
    expect(screen.queryByText('Choose an investment')).not.toBeNull();
    expect(posts(calls)).toHaveLength(0);
  });

  it('t3 form switching the kind clears the chosen account', async () => {
    const calls = await open();
    await pickKind('Investment');
    await chooseFund();
    await pickKind('Person');
    await pickKind('Investment');
    expect(select().textContent).not.toContain('Fund');
    await amountAndSubmit('300.00');
    expect(screen.queryByText('Choose an investment')).not.toBeNull();
    expect(posts(calls)).toHaveLength(0);
  });

  it('t3 form 409: shows the server text', async () => {
    const msg = "Fund holds 18 000.00, can't take out 20 000.00. Nothing was recorded";
    const calls = await open({ post: () => json({ detail: msg }, 409) });
    await pickKind('Investment');
    await userEvent.click(screen.getByRole('radio', { name: 'Taken out to cash' }));
    await chooseFund();
    await amountAndSubmit('20000.00');
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(await screen.findByText(msg)).toBeInTheDocument();
  });

  it('t3 form while the POST runs: the kind cannot be switched', async () => {
    let answer: (r: Response) => void = () => {};
    const calls = await open({ post: () => new Promise<Response>((resolve) => { answer = resolve; }) });
    await pickKind('Investment');
    await chooseFund();
    await amountAndSubmit('300.00');
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    const person = screen.getByRole('radio', { name: 'Person' });
    await waitFor(() => expect(person).toBeDisabled());
    answer(json({ detail: 'Nothing was recorded' }, 409));
    await waitFor(() => expect(person).toBeEnabled());
  });

  it('t3 form after a 409: a later error in the form does not mark the amount', async () => {
    const calls = await open({ post: () => json({ detail: 'Nothing was recorded' }, 409) });
    await pickKind('Investment');
    await chooseFund();
    await amountAndSubmit('300.00');
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    const amount = screen.getByLabelText('Amount UAH');
    await waitFor(() => expect(amount).toHaveAttribute('aria-invalid', 'true'));
    await userEvent.clear(amount);
    await userEvent.click(screen.getByRole('button', { name: 'Record transfer' }));
    expect(screen.queryByText('Enter an amount')).not.toBeNull();
    expect(amount).toHaveAttribute('aria-invalid', 'false');
  });
});

describe('Accounts page: t3 transfers list', () => {
  const LIST = [
    invTransfer('t-in', '2099-01-09'),
    invTransfer('t-out', '2099-01-05', { from_account: 'i-fund', from_name: 'Fund', to_account: 'cash-1', to_name: 'Cash', amount: '1500.00' }),
    tr('t-debt', '2099-01-01', { amount: '111.00' }),
  ];

  async function list(transfers: TransferRow[] = LIST) {
    stubApi({ accounts: withInvestments(), transfers });
    renderScreen();
    return screen.findAllByTestId('transfer-row');
  }

  const chip = (row: HTMLElement, text: string) =>
    Array.from(row.querySelectorAll('.chip')).find((c) => c.textContent === text);

  it('t3 list header: "Person or investment"', async () => {
    await list();
    expect(screen.queryByRole('columnheader', { name: 'Person or investment' })).not.toBeNull();
  });

  it('t3 list put in: neutral chip, account name and Undo', async () => {
    const rows = await list();
    expect(chip(rows[0], 'Put in from cash')?.classList.contains('chip-mcc'), 'chip-mcc').toBe(true);
    expect(within(rows[0]).queryByRole('cell', { name: 'Fund' })).not.toBeNull();
    expect(within(rows[0]).queryByRole('button', { name: 'Undo' })).not.toBeNull();
  });

  it('t3 list taken out: chip-ok, account name; the debt row stays', async () => {
    const rows = await list();
    expect(chip(rows[1], 'Taken out to cash')?.classList.contains('chip-ok'), 'chip-ok').toBe(true);
    expect(within(rows[1]).queryByRole('cell', { name: 'Fund' })).not.toBeNull();
    expect(chip(rows[2], 'Lent in cash')?.classList.contains('chip-over')).toBe(true);
    expect(within(rows[2]).queryByRole('cell', { name: 'Alex' })).not.toBeNull();
  });

  const BANK_TEXT = 'The bank has the same amount on 2026-12-19. If it is the same money, undo this transfer';

  it('t3 list same_as_bank_row: chip "Bank row too" and the sentence', async () => {
    const rows = await list([invTransfer('t-in', '2099-01-09', { same_as_bank_row: '2026-12-19' })]);
    expect(chip(rows[0], 'Bank row too')?.classList.contains('chip-over'), 'chip-over').toBe(true);
    expect(document.body.textContent).toContain(BANK_TEXT);
  });

  it('t3 list same_as_bank_row null: neither chip nor sentence', async () => {
    const rows = await list([
      invTransfer('t-in', '2099-01-09', { same_as_bank_row: '2026-12-19' }),
      invTransfer('t-null', '2099-01-01', { same_as_bank_row: null }),
    ]);
    expect(rows).toHaveLength(2);
    expect(screen.queryAllByText('Bank row too')).toHaveLength(1);
    expect((document.body.textContent ?? '').split('The bank has the same amount')).toHaveLength(2);
  });
});

// MF-45/T2 (red): the "Own money" / "With limit" switch of a card with a credit limit.
describe('Accounts page: card with a credit limit', () => {
  const KEY = 'moneyflow-with-limit';
  const CARD = bank('b-every', 'Everyday card', '-3200.00', { available: '16800.00' });
  const SECOND = bank('b-second', 'Second card', '500.00', { available: '1500.00' });
  const only = (...cards: AccountRow[]) => data([...cards, CASH, ...DEBTS]);
  const stored = () => JSON.parse(localStorage.getItem(KEY) ?? 'null') as Record<string, boolean> | null;

  function switchOf(name: string): HTMLElement {
    const found = within(bankRow(name)).queryByRole('radiogroup', { name: name + ': balance shown' });
    expect(found, 'switch of ' + name).not.toBeNull();
    return found!;
  }
  const radio = (name: string, label: 'Own money' | 'With limit') =>
    within(switchOf(name)).getByRole('radio', { name: label }) as HTMLInputElement;
  const pick = (name: string, label: 'Own money' | 'With limit') => userEvent.click(radio(name, label));
  const big = (name: string) => bankRow(name).querySelector('.acct-amount .num') as HTMLElement;
  const texts = (name: string) => Array.from(bankRow(name).querySelectorAll('*')).map((e) => e.textContent ?? '');
  const ownLines = (name: string) => texts(name).filter((t) => /^Own money [^A-Za-z]/.test(t));

  it('has a radiogroup "<name>: balance shown" with "Own money" checked and "With limit"', async () => {
    await show(only(CARD));
    expect(within(switchOf('Everyday card')).getAllByRole('radio')).toHaveLength(2);
    expect(radio('Everyday card', 'Own money').checked).toBe(true);
    expect(radio('Everyday card', 'With limit').checked).toBe(false);
  });

  it('available null: no switch, and a stored true is ignored', async () => {
    localStorage.setItem(KEY, '{"b-every":true}');
    await show(only(bank('b-every', 'Everyday card', '-3200.00')));
    expect(within(bankRow('Everyday card')).queryByRole('radiogroup')).toBeNull();
    expect(big('Everyday card').textContent).toBe(balance('-3200.00', 'UAH'));
    expect(ownLines('Everyday card')).toEqual([]);
  });

  it('"Own money" prints the balance and no "Own money <amount>" line', async () => {
    await show(only(CARD));
    expect(radio('Everyday card', 'Own money').checked).toBe(true);
    expect(big('Everyday card').textContent).toBe(balance('-3200.00', 'UAH'));
    expect(ownLines('Everyday card')).toEqual([]);
  });

  it('"With limit" prints available as the big number and "Own money <balance>" under it', async () => {
    await show(only(CARD));
    await pick('Everyday card', 'With limit');
    expect(big('Everyday card').textContent).toBe(balance('16800.00', 'UAH'));
    expect(texts('Everyday card')).toContain('Own money ' + balance('-3200.00', 'UAH'));
  });

  const dollar = (uah: string | null) =>
    bank('b-usd', 'Dollar card', '-10.00', { currency: 'USD', balance_uah: uah, available: '490.00' });

  it('USD card: "Own money" looks as before, "With limit" puts the hryvnia value in the own money line', async () => {
    await show(only(dollar('-450.00')));
    expect(radio('Dollar card', 'Own money').checked).toBe(true);
    expect(big('Dollar card').textContent).toBe(balance('-10.00', 'USD'));
    expect(texts('Dollar card')).toContain(approx(uahExact('-450.00')));
    expect(ownLines('Dollar card')).toEqual([]);
    await pick('Dollar card', 'With limit');
    expect(big('Dollar card').textContent).toBe(balance('490.00', 'USD'));
    expect(texts('Dollar card')).toContain('Own money ' + balance('-10.00', 'USD') + ', ' + approx(uahExact('-450.00')));
    expect(texts('Dollar card')).not.toContain(approx(uahExact('-450.00')));
  });

  it('USD card with no rate: the own money line says "no rate, not in the total"', async () => {
    await show(only(dollar(null)));
    await pick('Dollar card', 'With limit');
    expect(texts('Dollar card')).toContain('Own money ' + balance('-10.00', 'USD') + ', no rate, not in the total');
    expect(texts('Dollar card')).not.toContain('no rate, not in the total');
  });

  it('red follows the printed number: own money below zero, available above', async () => {
    await show(only(CARD));
    await pick('Everyday card', 'With limit');
    expect(big('Everyday card')).not.toHaveClass('acct-over');
    expect(bankRow('Everyday card').querySelector('.acct-over')).toBeNull();
    await pick('Everyday card', 'Own money');
    expect(big('Everyday card')).toHaveClass('acct-over');
  });

  it('red follows the printed number: available below zero is red too', async () => {
    await show(only(bank('b-every', 'Everyday card', '-25000.00', { available: '-5000.00' })));
    await pick('Everyday card', 'With limit');
    expect(big('Everyday card').textContent).toBe(balance('-5000.00', 'UAH'));
    expect(big('Everyday card')).toHaveClass('acct-over');
  });

  it('the total, the tiles and the section sum stay the same when the switch moves', async () => {
    await show(only(CARD));
    const sums = () => [region('Total').textContent, ...tiles(), region('Bank accounts').querySelector('.acct-sum')?.textContent];
    const before = sums();
    await pick('Everyday card', 'With limit');
    expect(big('Everyday card').textContent).toBe(balance('16800.00', 'UAH'));
    expect(sums()).toEqual(before);
  });

  it('two cards: switching one leaves the other, and the radio names differ', async () => {
    await show(only(CARD, SECOND));
    const namesOf = (card: string) => [radio(card, 'Own money').name, radio(card, 'With limit').name];
    const [first, second] = [namesOf('Everyday card'), namesOf('Second card')];
    expect(first[0]).toBe(first[1]);
    expect(second[0]).toBe(second[1]);
    expect(first[0]).not.toBe(second[0]);
    await pick('Everyday card', 'With limit');
    expect(radio('Second card', 'Own money').checked).toBe(true);
    expect(big('Second card').textContent).toBe(balance('500.00', 'UAH'));
  });

  it('stores the choice under moneyflow-with-limit and a new render reads it back', async () => {
    await show(only(CARD));
    await pick('Everyday card', 'With limit');
    expect(stored()).toEqual({ 'b-every': true });
    await pick('Everyday card', 'Own money');
    expect(big('Everyday card').textContent).toBe(balance('-3200.00', 'UAH'));
    expect(stored()?.['b-every'] ?? false).toBe(false);
    await pick('Everyday card', 'With limit');
    cleanup();
    await show(only(CARD));
    expect(radio('Everyday card', 'With limit').checked).toBe(true);
    expect(big('Everyday card').textContent).toBe(balance('16800.00', 'UAH'));
  });

  it('localStorage that throws: own money at first, and the switch still works', async () => {
    // only this key: other storage reads on the page are not what is tested here
    const boom = vi.fn((key: string) => {
      if (key === KEY) throw new Error('storage blocked');
      return null;
    });
    // a fresh copy, so the choice kept in memory does not leak into other tests
    vi.resetModules();
    const fresh = await import('./Accounts');
    vi.stubGlobal('localStorage', { getItem: boom, setItem: boom, removeItem: boom, clear: () => undefined });
    stubApi({ accounts: only(CARD) });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/accounts']}>
          <fresh.AccountsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findAllByTestId('transfer-row');
    expect(radio('Everyday card', 'Own money').checked).toBe(true);
    await pick('Everyday card', 'With limit');
    expect(radio('Everyday card', 'With limit').checked).toBe(true);
    expect(big('Everyday card').textContent).toBe(balance('16800.00', 'UAH'));
  });

  it('broken JSON under the key reads as own money', async () => {
    localStorage.setItem(KEY, '{"b-every":');
    await show(only(CARD));
    expect(radio('Everyday card', 'Own money').checked).toBe(true);
    expect(big('Everyday card').textContent).toBe(balance('-3200.00', 'UAH'));
  });

  it('a stale card with a limit keeps the "old" chip and has the switch', async () => {
    await show(only({ ...CARD, stale: true }));
    switchOf('Everyday card');
    expect(bankRow('Everyday card').querySelector('.chip.chip-over')?.textContent).toBe('old');
  });
});

describe('MF-54/T4: the bank load card on Accounts', () => {
  const loaded = () => json(doneLoad(at(9, 7, 3, 0, 2020)));
  const WORDS = 'Bank loaded 9 Jan, 07:03';
  const follows = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

  it.each([['computer', false], ['phone', true]])('%s: stands under the page header, before the balances', async (_name, phone) => {
    stubMedia(phone);
    stubApi({ bank: loaded });
    renderScreen();
    const card = await screen.findByText(WORDS);
    const cash = await screen.findByText('Cash in hand');
    expect(follows(screen.getByRole('heading', { level: 1 }), card)).toBe(true);
    expect(follows(card, cash)).toBe(true);
  });

  it('is there while the balances still load', async () => {
    stubApi({ bank: loaded });
    const inner = globalThis.fetch;
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).startsWith('/api/accounts') ? new Promise<Response>(() => undefined) : inner(input, init));
    renderScreen();
    expect(await screen.findByText(WORDS)).toBeInTheDocument();
    expect(screen.queryByText('Cash in hand')).toBeNull();
  });

  it('a failed GET shows no card and leaves the screen', async () => {
    const calls = stubApi({ bank: () => json({ detail: 'boom' }, 500) });
    renderScreen();
    expect(await screen.findByText('Cash in hand')).toBeInTheDocument();
    await waitFor(() => expect(calls.map((c) => c.url)).toContain('/api/bank-load'));
    expect(screen.queryByText(/Bank loaded|Load now/)).toBeNull();
  });
});

describe('Accounts page with base EUR (MF-50/T5 A6)', () => {
  beforeEach(() => setBaseCurrency('EUR'));
  afterEach(() => setBaseCurrency('UAH'));

  const eur = { currency: 'EUR' };
  const EUR_ACCOUNTS: AccountsData = {
    total: { ...TOTAL, currency: 'EUR', rates: [] },
    accounts: [
      bank('b-main', 'Main card', '120.00', eur),
      uahRow('cash-1', 'Cash', 'cash', '50.00', eur),
      uahRow('p-alex', 'Alex', 'debt', '80.00', eur),
    ],
  };

  it('labels the transfer amount with EUR', async () => {
    stubApi({ accounts: EUR_ACCOUNTS });
    renderScreen();
    await screen.findByText('Record a transfer');
    expect(screen.queryByLabelText('Amount EUR')).not.toBeNull();
  });

  it('puts € by the transfer amount', async () => {
    stubApi({ accounts: EUR_ACCOUNTS });
    renderScreen();
    await screen.findByText('Record a transfer');
    const box = document.getElementById('acct-amount')?.closest('.acct-suffix');
    expect(box?.querySelector('.field-suffix-unit')?.textContent?.trim()).toBe('€');
  });

  it('shows no converted second line on a bank row in the base currency', async () => {
    stubApi({ accounts: EUR_ACCOUNTS });
    renderScreen();
    const row = await screen.findByTestId('bank-account');
    expect(row).toHaveTextContent('120.00');
    expect(row.textContent).not.toContain('≈');
  });
});

describe('Accounts page: the debts switch', () => {
  const LABEL = 'Include owed to me';
  const off = () => localStorage.setItem(WITH_DEBTS_KEY, '{"total":false}');
  const FULL = uahText('60 575');
  const REST = uahText('57 375');
  const big = () => region('Total').querySelector('.acct-big')?.textContent;
  const theSwitch = () => {
    const found = screen.queryByRole('switch', { name: LABEL });
    expect(found, 'switch ' + LABEL).not.toBeNull();
    return found as HTMLInputElement;
  };

  it('is on by default, with the full sum and no "without" text', async () => {
    await show();
    expect(theSwitch().checked).toBe(true);
    expect(within(region('Total')).getByRole('switch', { name: LABEL })).toBe(theSwitch());
    expect(big()).toBe(FULL);
    expect(screen.queryByTestId('total-without')).toBeNull();
  });

  it('off: the sum minus debts, and says how much is left out', async () => {
    off();
    await show();
    expect(theSwitch().checked).toBe(false);
    expect(big()).toBe(REST);
    expect(byTestId('total-without').textContent).toBe('without ' + balance('3200.00', 'UAH') + ' owed to me');
  });

  it('on: the "without" line holds its width unseen, so the tiles beside it do not wrap', async () => {
    await show();
    const held = region('Total').querySelector('.acct-without');
    expect(held?.textContent).toBe('without ' + balance('3200.00', 'UAH') + ' owed to me');
    expect(held?.classList.contains('acct-held')).toBe(true);
    expect(held?.getAttribute('aria-hidden')).toBe('true');
    await userEvent.click(theSwitch());
    expect(byTestId('total-without').classList.contains('acct-held')).toBe(false);
    expect(byTestId('total-without').getAttribute('aria-hidden')).toBeNull();
  });

  it('turning it off and on again moves the sum at once', async () => {
    await show();
    await userEvent.click(theSwitch());
    expect(big()).toBe(REST);
    await userEvent.click(theSwitch());
    expect(big()).toBe(FULL);
    expect(screen.queryByTestId('total-without')).toBeNull();
  });

  it('off: the "Owed to me" tile, the section sum and the People rows keep their sums', async () => {
    off();
    await show();
    expect(big()).toBe(REST);
    expectTiles(uahText('56 125'), uahText('1 250'), '0.00 ₴', uahText('3 200'));
    const people = region('People who owe me');
    expect(leaves(people)).toContain(uahText('3 200'));
    const rows = within(people).getAllByTestId('debt-account').map((r) => r.querySelector('.acct-amount')?.textContent);
    expect(rows).toEqual([balance('800.00', 'UAH'), balance('2400.00', 'UAH'), balance('0.00', 'UAH')]);
  });

  it('no debts: no switch and the full sum, even with "off" stored', async () => {
    off();
    await show();
    theSwitch();
    for (const by_kind of [TOTAL.by_kind.filter((k) => k.kind !== 'debt'), [{ kind: 'debt', amount: '0.00' }]]) {
      cleanup();
      await show(data(ACCOUNTS.accounts, { by_kind }));
      expect(screen.queryByRole('switch', { name: LABEL })).toBeNull();
      expect(big()).toBe(FULL);
      expect(screen.queryByTestId('total-without')).toBeNull();
    }
  });

  it('off: a debt with no rate stays in "Not counted" and is not taken out again', async () => {
    off();
    const dan = row('p-dan', 'Dan', 'debt', { currency: 'USD', balance: '40.00', balance_uah: null });
    await show(data([...ACCOUNTS.accounts, dan], { left_out: ['b-other', 'p-dan'] }));
    expect(big()).toBe(REST);
    expect(byTestId('total-without').textContent).toBe('without ' + balance('3200.00', 'UAH') + ' owed to me');
    expect(noteText()).toContain('Not counted: Other bank, Dan.');
  });
});
