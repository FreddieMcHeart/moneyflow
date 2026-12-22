import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AccountRow, AccountsScreen as AccountsData } from '../api';
import App from '../App';
import { balance } from '../format';
import { AccountsScreen } from '../screens/Accounts';
import { SIDEBAR_KEY } from '../sidebar';
import { SidebarBalances } from './SidebarBalances';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

const row = (id: string, name: string, kind: AccountRow['kind'], value: string | null, over: Partial<AccountRow> = {}): AccountRow => ({
  id,
  name,
  kind,
  owner: 'Alex',
  currency: 'UAH',
  balance: value,
  balance_uah: value,
  read_at: null,
  stale: false,
  ...over,
});

// not alphabetical on purpose
const MAIN = row('b-main', 'Main card', 'bank', '12500.00');
const EVERYDAY = row('b-every', 'Everyday card', 'bank', '-3200.00');
const DOLLAR = row('b-usd', 'Dollar card', 'bank', '985.00', { currency: 'USD', balance_uah: '44325.00' });
const CASH = row('cash-1', 'Cash in hand', 'cash', '1250.00');
const DEBT = row('p-bella', 'Bella', 'debt', '2400.00');
const INVESTMENT = row('i-1', 'Savings bond', 'investment', '5000.00');
const SHOWN = [MAIN, EVERYDAY, DOLLAR, CASH];

const data = (accounts: AccountRow[] = [...SHOWN, DEBT], total: Partial<AccountsData['total']> = {}): AccountsData => ({
  total: { amount: '57275.00', currency: 'UAH', rates: [], by_kind: [], left_out: [], ...total },
  accounts,
});

type Reply = () => Response | Promise<Response>;

function stubFetch(accounts: Reply) {
  const fn = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith('/api/accounts')) return Promise.resolve(accounts());
    if (url.startsWith('/api/transfers')) return Promise.resolve(json([]));
    return Promise.reject(new Error('no network in tests'));
  });
  vi.stubGlobal('fetch', fn);
  return () => fn.mock.calls.filter(([u]) => String(u).startsWith('/api/accounts')).length;
}

function deferred() {
  let resolve: (r: Response) => void = () => undefined;
  const promise = new Promise<Response>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

const newClient = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

function renderBlock(path = '/', client = newClient()) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <SidebarBalances />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function block(container: HTMLElement): Promise<HTMLElement> {
  await waitFor(() => expect(container.querySelector('.side-bal'), 'the balances block').not.toBeNull());
  return container.querySelector('.side-bal') as HTMLElement;
}

async function show(response: AccountsData, path = '/') {
  stubFetch(() => json(response));
  const view = renderBlock(path);
  return { ...view, root: await block(view.container) };
}

const text = (el: Element, selector: string) => el.querySelector(selector)?.textContent ?? null;
const lines = (root: HTMLElement) => [...root.querySelectorAll<HTMLElement>('.side-bal-line')];
const names = (root: HTMLElement) => lines(root).map((l) => text(l, '.side-bal-name'));
const line = (root: HTMLElement, name: string) => {
  const found = lines(root).find((l) => text(l, '.side-bal-name') === name);
  expect(found, 'line ' + name).toBeDefined();
  return found as HTMLElement;
};
const amount = (root: HTMLElement, name: string) => line(root, name).querySelector('.side-bal-amount') as HTMLElement;

beforeEach(() => {
  localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('SidebarBalances (MF-41/T1)', () => {
  it("shows the total and a line per bank and cash account in the API's order, each in its own currency", async () => {
    const { root } = await show(data());
    expect(text(root, '.side-bal-label')).toBe('Total');
    expect(text(root, '.side-bal-total')).toBe(balance('57275.00', 'UAH'));
    expect(names(root)).toEqual(['Main card', 'Everyday card', 'Dollar card', 'Cash in hand']);
    expect(lines(root).map((l) => text(l, '.side-bal-amount'))).toEqual([
      balance('12500.00', 'UAH'),
      balance('-3200.00', 'UAH'),
      balance('985.00', 'USD'),
      balance('1250.00', 'UAH'),
    ]);
  });

  it('counts a debt and an investment in "+N more" instead of listing them, and has no last row when N is 0', async () => {
    const hidden = await show(data([MAIN, DEBT, CASH, INVESTMENT]));
    expect(names(hidden.root)).toEqual(['Main card', 'Cash in hand']);
    expect(text(hidden.root, '.side-bal-last .side-bal-more')).toBe('+2 more');
    hidden.unmount();
    const none = await show(data(SHOWN));
    expect(lines(none.root)).toHaveLength(4);
    expect(none.root.querySelector('.side-bal-last')).toBeNull();
  });

  it('says "+N more, 1 old" for a stale hidden account; a stale shown one has the "old" chip and is not in that count', async () => {
    const { root } = await show(data([{ ...MAIN, stale: true }, CASH, { ...DEBT, stale: true }, INVESTMENT]));
    expect(text(root, '.side-bal-more')).toBe('+2 more, 1 old');
    const chip = within(line(root, 'Main card')).getByText('old');
    expect(chip).toHaveClass('chip', 'chip-over');
    expect(chip.previousElementSibling).toHaveClass('side-bal-name');
    expect(chip.nextElementSibling).toHaveClass('side-bal-amount');
    expect(within(line(root, 'Cash in hand')).queryByText('old')).toBeNull();
  });

  it('marks a negative amount with the class of the Accounts page, but not "-0.00"', async () => {
    const { root } = await show(data([EVERYDAY, { ...MAIN, balance: '-0.00' }, CASH]));
    expect(amount(root, 'Everyday card')).toHaveClass('acct-over');
    expect(amount(root, 'Main card')).not.toHaveClass('acct-over');
    expect(amount(root, 'Main card').textContent).toBe(balance('0.00', 'UAH'));
    expect(amount(root, 'Cash in hand')).not.toHaveClass('acct-over');
  });

  it('shows "No balance" for a null balance', async () => {
    const { root } = await show(data([{ ...MAIN, balance: null, balance_uah: null }, CASH]));
    expect(amount(root, 'Main card')).toHaveClass('side-bal-amount', 'side-bal-none');
    expect(amount(root, 'Main card').textContent).toBe('No balance');
    expect(amount(root, 'Cash in hand')).not.toHaveClass('side-bal-none');
  });

  it('says "1 not counted" from left_out, also for a hidden account, and nothing when left_out is empty', async () => {
    const left = await show(data([MAIN, DEBT], { left_out: ['p-bella'] }));
    expect(text(left.root, '.side-bal-out')).toBe('1 not counted');
    left.unmount();
    const none = await show(data([MAIN, DEBT]));
    expect(none.root.querySelector('.side-bal-label')).not.toBeNull();
    expect(none.root.querySelector('.side-bal-out')).toBeNull();
  });

  it('links the total and the lines to /accounts with the currency query and a name; the last row is outside the link', async () => {
    const counted = await show(data(), '/months?month=2026-12&currency=USD');
    const link = within(counted.root).getByRole('link');
    expect(link).toHaveClass('side-bal-link');
    expect(link).toHaveAttribute('href', '/accounts?currency=USD');
    expect(link).toHaveAccessibleName('Accounts, total ' + balance('57275.00', 'UAH'));
    expect(counted.root.firstElementChild).toBe(link);
    expect(link.querySelector('.side-bal-total')).not.toBeNull();
    expect(link.querySelectorAll('.side-bal-line')).toHaveLength(4);
    const last = counted.root.querySelector('.side-bal-last') as HTMLElement;
    expect(last).not.toBeNull();
    expect(link.contains(last)).toBe(false);
    expect(link.nextElementSibling).toBe(last);
    expect(counted.root.closest('nav')).toBeNull();
    expect(within(counted.root).queryByRole('navigation')).toBeNull();
    counted.unmount();
    const left = await show(data([MAIN, DEBT], { left_out: ['p-bella'] }));
    const plain = within(left.root).getByRole('link');
    expect(plain).toHaveAttribute('href', '/accounts');
    expect(plain).toHaveAccessibleName('Accounts, total ' + balance('57275.00', 'UAH') + ', 1 not counted');
  });

  it('renders nothing while the first request is pending', async () => {
    const reply = deferred();
    const calls = stubFetch(() => reply.promise);
    const { container } = renderBlock();
    expect(container).toBeEmptyDOMElement();
    await waitFor(() => expect(calls()).toBe(1));
    expect(container).toBeEmptyDOMElement();
    reply.resolve(json(data()));
    await block(container);
  });

  it('says "Balances didn\'t load" when the request fails, still as a link to /accounts', async () => {
    stubFetch(() => json({ detail: 'boom' }, 500));
    const { container } = renderBlock('/?currency=ALL');
    const root = await block(container);
    const link = within(root).getByRole('link');
    expect(link).toHaveClass('side-bal-link');
    expect(link).toHaveAttribute('href', '/accounts?currency=ALL');
    expect(link).toHaveTextContent("Balances didn't load");
    expect(link).toHaveAccessibleName("Accounts, balances didn't load");
    expect(root.children).toHaveLength(1);
  });

  it("keeps saying \"Balances didn't load\" while a failed first request is sent again", async () => {
    const again = deferred();
    let calls = 0;
    const asked = stubFetch(() => (calls++ === 0 ? json({ detail: 'down' }, 500) : again.promise));
    const client = newClient();
    const { container } = renderBlock('/', client);
    expect(await block(container)).toHaveTextContent("Balances didn't load");
    act(() => {
      void client.refetchQueries({ queryKey: ['accounts'] });
    });
    await waitFor(() => expect(asked()).toBe(2));
    await waitFor(() => expect(client.isFetching()).toBe(1));
    expect(container.querySelector('.side-bal')).toHaveTextContent("Balances didn't load");
    await act(async () => again.resolve(json(data())));
    await waitFor(() => expect(container.querySelector('.side-bal-total')).not.toBeNull());
  });

  it('keeps the old numbers when a refresh fails', async () => {
    let fail = false;
    const calls = stubFetch(() => (fail ? json({ detail: 'boom' }, 500) : json(data())));
    const client = newClient();
    const { container } = renderBlock('/', client);
    await block(container);
    fail = true;
    await act(() => client.refetchQueries({ queryKey: ['accounts'] }));
    expect(calls()).toBe(2);
    await waitFor(() => expect(client.getQueryState(['accounts'])?.status).toBe('error'));
    const root = await block(container);
    expect(text(root, '.side-bal-total')).toBe(balance('57275.00', 'UAH'));
    expect(lines(root)).toHaveLength(4);
    expect(screen.queryByText("Balances didn't load")).toBeNull();
  });

  it('prints the total and each shown account as the Accounts page does, from the same response', async () => {
    const response = data([MAIN, EVERYDAY, DOLLAR, { ...MAIN, id: 'b-none', name: 'Other card', balance: null, balance_uah: null }, CASH, DEBT]);
    stubFetch(() => json(response));
    const { container } = render(
      <QueryClientProvider client={newClient()}>
        <MemoryRouter initialEntries={['/accounts']}>
          <SidebarBalances />
          <AccountsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const root = await block(container);
    await screen.findAllByTestId('bank-account');
    expect(text(root, '.side-bal-total')).toBe(text(container, '.acct-big'));
    const page = [...screen.getAllByTestId('bank-account'), screen.getByTestId('cash-account')].map((r) => [
      text(r, '.acct-label'),
      r.querySelector('.acct-amount')?.firstElementChild?.textContent ?? text(r, '.acct-amount'),
    ]);
    expect(page).toHaveLength(5);
    expect(lines(root).map((l) => [text(l, '.side-bal-name'), text(l, '.side-bal-amount')])).toEqual(page);
  });
});

describe('the balances block in App (MF-41/T1)', () => {
  const LINKS = ['This cycle', 'Months', 'Transactions', 'Plan', 'Categories', 'Accounts'];

  const renderApp = () =>
    render(
      <MemoryRouter initialEntries={['/categories']}>
        <App />
      </MemoryRouter>,
    );
  const nav = (c: HTMLElement) => c.querySelector('#sidebar-nav') as HTMLElement;
  const heading = (name: string) => screen.findByRole('heading', { level: 1, name });
  const sixLinksAndOneWorks = async (container: HTMLElement) => {
    expect(within(nav(container)).getAllByRole('link')).toHaveLength(6);
    for (const name of LINKS) expect(within(nav(container)).getByRole('link', { name: new RegExp('^' + name) })).toBeInTheDocument();
    await userEvent.click(within(nav(container)).getByRole('link', { name: 'Months' }));
    expect(await heading('Months')).toBeInTheDocument();
  };

  it('sits in the sidebar between the nav and the bottom part, on two different pages', async () => {
    stubFetch(() => json(data()));
    const { container } = renderApp();
    const check = async () => {
      const root = await block(container);
      expect(container.querySelectorAll('.side-bal')).toHaveLength(1);
      expect(root.closest('aside.sidebar')).not.toBeNull();
      expect(root.closest('nav')).toBeNull();
      expect(root.previousElementSibling).toBe(nav(container));
      expect(root.nextElementSibling).toHaveClass('sidebar-bottom');
      expect(within(nav(container)).getAllByRole('link')).toHaveLength(6);
    };
    expect(await heading('Categories')).toBeInTheDocument();
    await check();
    await userEvent.click(within(nav(container)).getByRole('link', { name: 'Months' }));
    expect(await heading('Months')).toBeInTheDocument();
    await check();
  });

  it('leaves the 6 links working while /api/accounts hangs', async () => {
    const reply = deferred();
    const calls = stubFetch(() => reply.promise);
    const { container } = renderApp();
    await waitFor(() => expect(calls()).toBe(1));
    expect(container.querySelector('.side-bal')).toBeNull();
    await sixLinksAndOneWorks(container);
    reply.resolve(json(data()));
    await block(container);
  });

  it('leaves the 6 links working when /api/accounts fails', async () => {
    // a 404 is the one error App does not retry
    stubFetch(() => json({ detail: 'boom' }, 404));
    const { container } = renderApp();
    const root = await block(container);
    expect(root).toHaveTextContent("Balances didn't load");
    await sixLinksAndOneWorks(container);
  });

  it('is not mounted and asks nothing while the sidebar is collapsed; expanding it makes the request', async () => {
    localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: true, width: 224 }));
    const calls = stubFetch(() => json(data()));
    const { container } = renderApp();
    expect(await heading('Categories')).toBeInTheDocument();
    expect(container.querySelector('.side-bal')).toBeNull();
    expect(calls()).toBe(0);
    await userEvent.click(screen.getByRole('button', { name: 'Expand sidebar' }));
    await block(container);
    expect(calls()).toBe(1);
  });
});
