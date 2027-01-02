import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AccountRow, AccountsScreen as AccountsData } from '../api';
import App from '../App';
import { balance } from '../format';
import { AccountsScreen } from '../screens/Accounts';
import { SIDEBAR_KEY } from '../sidebar';
import { SIDEBAR_ACCOUNTS_KEY } from '../sidebarAccounts';
import { WITH_DEBTS_KEY } from '../withDebts';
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
  available: null,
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
    if (url === '/api/cash-edits') return Promise.resolve(json([]));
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

const choose = (entries: Record<string, boolean>) => localStorage.setItem(SIDEBAR_ACCOUNTS_KEY, JSON.stringify(entries));
const CHOOSE = 'Choose accounts for the sidebar';
function chooseButton(root: HTMLElement): HTMLElement {
  const b = within(root).queryByRole('button', { name: CHOOSE });
  expect(b, 'the "Choose" button').not.toBeNull();
  return b as HTMLElement;
}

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

  it('counts a debt and an investment in "+N more" instead of listing them; with N 0 the last row has only "Choose"', async () => {
    const hidden = await show(data([MAIN, DEBT, CASH, INVESTMENT]));
    expect(names(hidden.root)).toEqual(['Main card', 'Cash in hand']);
    expect(text(hidden.root, '.side-bal-last .side-bal-more')).toBe('+2 more');
    hidden.unmount();
    const none = await show(data(SHOWN));
    expect(lines(none.root)).toHaveLength(4);
    expect(none.root.querySelector('.side-bal-last')).not.toBeNull();
    expect(none.root.querySelector('.side-bal-more')).toBeNull();
    chooseButton(none.root);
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

describe('choosing the accounts (MF-41/T2)', () => {
  const BOTH = ['Main card', 'Everyday card', 'Dollar card', 'Cash in hand'];

  it('a tick changes the list at once, the total does not move, and the choice survives a new mount', async () => {
    const first = await show(data());
    const total = text(first.root, '.side-bal-total');
    await userEvent.click(chooseButton(first.root));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Bella' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Main card' }));
    const after = ['Everyday card', 'Dollar card', 'Cash in hand', 'Bella'];
    expect(names(first.root)).toEqual(after);
    expect(text(first.root, '.side-bal-total')).toBe(total);
    expect(text(first.root, '.side-bal-more')).toBe('+1 more');
    first.unmount();
    const second = await show(data());
    expect(names(second.root)).toEqual(after);
    expect(text(second.root, '.side-bal-total')).toBe(total);
  });

  it('with nothing chosen it is the total and the last row, with no line', async () => {
    choose(Object.fromEntries(SHOWN.map((a) => [a.id, false])));
    const { root } = await show(data());
    expect(lines(root)).toHaveLength(0);
    expect(text(root, '.side-bal-total')).toBe(balance('57275.00', 'UAH'));
    expect(text(root, '.side-bal-more')).toBe('+5 more');
    chooseButton(root);
    expect(within(root).getByRole('link')).toHaveAccessibleName('Accounts, total ' + balance('57275.00', 'UAH'));
  });

  it('with everything chosen there is no "+N more" and "Choose" stays', async () => {
    choose({ 'p-bella': true, 'i-1': true });
    const { root } = await show(data([...SHOWN, DEBT, INVESTMENT]));
    expect(names(root)).toEqual([...BOTH, 'Bella', 'Savings bond']);
    expect(root.querySelector('.side-bal-more')).toBeNull();
    chooseButton(root.querySelector('.side-bal-last') as HTMLElement);
  });

  it('counts the hidden old accounts by the choice, not by the kind', async () => {
    choose({ 'b-main': false, 'p-bella': true });
    const { root } = await show(data([{ ...MAIN, stale: true }, CASH, { ...DEBT, stale: true }]));
    expect(names(root)).toEqual(['Cash in hand', 'Bella']);
    expect(text(root, '.side-bal-more')).toBe('+1 more, 1 old');
  });

  it('prints a chosen person with the same amount string as the Accounts page', async () => {
    choose({ 'p-bella': true });
    stubFetch(() => json(data()));
    const { container } = render(
      <QueryClientProvider client={newClient()}>
        <MemoryRouter initialEntries={['/accounts']}>
          <SidebarBalances />
          <AccountsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const root = await block(container);
    const person = await screen.findByTestId('debt-account');
    expect(amount(root, 'Bella').textContent).toBe(text(person, '.acct-amount'));
  });

  it('9 AC2: after a cash save the page and the sidebar both show the new amount', async () => {
    let cash = '1250.00';
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.startsWith('/api/accounts')) return Promise.resolve(json(data([MAIN, { ...CASH, balance: cash, balance_uah: cash }])));
        if (url.startsWith('/api/transfers')) return Promise.resolve(json([]));
        if (url.startsWith('/api/categories')) return Promise.resolve(json({ categories: [] }));
        if (url === '/api/cash-edits' && init?.method === 'POST') {
          cash = '950.00';
          const made = { id: 'ce-1', date: '2026-12-23', kind: 'correction', difference: '-300.00', counted: cash, category: null, subcategory: null, created_at: '2026-12-23T10:00:00' };
          return Promise.resolve(json(made, 201));
        }
        if (url === '/api/cash-edits') return Promise.resolve(json([]));
        return Promise.reject(new Error('unexpected url ' + url));
      }),
    );
    const { container } = render(
      <QueryClientProvider client={newClient()}>
        <MemoryRouter initialEntries={['/accounts']}>
          <SidebarBalances />
          <AccountsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const root = await block(container);
    const page = await screen.findByTestId('cash-account');
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Edit cash in hand' }), 'the pencil').not.toBeNull());
    await userEvent.click(screen.getByRole('button', { name: 'Edit cash in hand' }));
    const input = screen.getByLabelText('I have now, UAH');
    await userEvent.clear(input);
    await userEvent.type(input, '950');
    await userEvent.click(screen.getByRole('radio', { name: 'Correction' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(amount(root, 'Cash in hand').textContent).toBe(balance('950.00', 'UAH')));
    await waitFor(() => expect(text(page, '.acct-amount')).toBe(balance('950.00', 'UAH')));
  });

  it('a new bank account in a refetch shows, a new person does not', async () => {
    choose({ 'b-main': false });
    let response = data([MAIN, CASH]);
    stubFetch(() => json(response));
    const client = newClient();
    const { container } = renderBlock('/', client);
    const root = await block(container);
    expect(names(root)).toEqual(['Cash in hand']);
    response = data([MAIN, CASH, EVERYDAY, DEBT]);
    await act(() => client.refetchQueries({ queryKey: ['accounts'] }));
    await waitFor(() => expect(names(container)).toEqual(['Cash in hand', 'Everyday card']));
    expect(text(container, '.side-bal-more')).toBe('+2 more');
  });

  it('has "Choose" once loaded, and none in the error state or with no accounts', async () => {
    const loaded = await show(data());
    chooseButton(loaded.root);
    loaded.unmount();
    const empty = await show(data([]));
    expect(within(empty.root).queryByRole('button')).toBeNull();
    expect(empty.root.querySelector('.side-bal-last')).toBeNull();
    empty.unmount();
    stubFetch(() => json({ detail: 'boom' }, 500));
    const { container } = renderBlock();
    const root = await block(container);
    expect(root).toHaveTextContent("Balances didn't load");
    expect(within(root).queryByRole('button')).toBeNull();
  });

  const renderApp = async () => {
    stubFetch(() => json(data()));
    const view = render(
      <MemoryRouter initialEntries={['/categories']}>
        <App />
      </MemoryRouter>,
    );
    return { ...view, root: await block(view.container) };
  };

  it('collapsing the sidebar closes the panel', async () => {
    const { root } = await renderApp();
    await userEvent.click(chooseButton(root));
    expect(screen.queryByRole('dialog', { name: 'Shown in the sidebar' })).not.toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('the panel goes away with the block even without an outside press', async () => {
    const { root } = await renderApp();
    await userEvent.click(chooseButton(root));
    // click only: no mousedown, so the outside-press close can't be what closes it
    fireEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it("the tab order is the block's link, then \"Choose\", then Collapse", async () => {
    const { root } = await renderApp();
    const button = chooseButton(root);
    act(() => within(root).getByRole('link').focus());
    await userEvent.tab();
    expect(button).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole('button', { name: 'Collapse sidebar' })).toHaveFocus();
  });
});

// MF-45/T2 (red): the sidebar prints the number the Accounts page prints.
describe('SidebarBalances: card with a credit limit', () => {
  const CARD = row('b-every', 'Everyday card', 'bank', '-3200.00', { available: '16800.00' });
  const limitOn = () => localStorage.setItem('moneyflow-with-limit', '{"b-every":true}');
  // the name is matched as a prefix: "+ limit" may sit in the same element
  const cardLine = (root: HTMLElement) => {
    const found = lines(root).find((l) => l.textContent?.startsWith('Everyday card'));
    expect(found, 'line Everyday card').toBeDefined();
    return found as HTMLElement;
  };
  const printed = (root: HTMLElement) => cardLine(root).querySelector('.side-bal-amount') as HTMLElement;

  it('choice on: prints available and "+ limit" after the name', async () => {
    limitOn();
    const { root } = await show(data([CARD]));
    expect(printed(root).textContent).toBe(balance('16800.00', 'UAH'));
    const mark = within(cardLine(root)).queryByText('+ limit');
    expect(mark, '"+ limit"').not.toBeNull();
    const all = cardLine(root).textContent ?? '';
    expect(all.indexOf('+ limit')).toBeGreaterThan(all.indexOf('Everyday card'));
    expect(all.indexOf('+ limit')).toBeLessThan(all.indexOf(balance('16800.00', 'UAH')));
  });

  it('choice off: prints the balance and no "+ limit"', async () => {
    const { root } = await show(data([CARD]));
    expect(printed(root).textContent).toBe(balance('-3200.00', 'UAH'));
    expect(cardLine(root)).not.toHaveTextContent('+ limit');
  });

  it('available null with a stored true: the balance and no "+ limit"', async () => {
    limitOn();
    const { root } = await show(data([EVERYDAY]));
    expect(printed(root).textContent).toBe(balance('-3200.00', 'UAH'));
    expect(cardLine(root)).not.toHaveTextContent('+ limit');
  });

  it('red follows the printed number: not red when available is above zero', async () => {
    limitOn();
    const { root } = await show(data([CARD]));
    expect(printed(root)).not.toHaveClass('acct-over');
  });

  it('red follows the printed number: red when available is below zero', async () => {
    limitOn();
    const { root } = await show(data([{ ...CARD, balance: '100.00', available: '-5.00' }]));
    expect(printed(root)).toHaveClass('acct-over');
  });

  it('moving the switch on the page changes the sidebar number at once, not its total', async () => {
    stubFetch(() => json(data([CARD])));
    const view = render(
      <QueryClientProvider client={newClient()}>
        <MemoryRouter initialEntries={['/accounts']}>
          <SidebarBalances />
          <AccountsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const root = await block(view.container);
    await screen.findByTestId('bank-account');
    const total = text(root, '.side-bal-total');
    expect(printed(root).textContent).toBe(balance('-3200.00', 'UAH'));
    expect(within(root).queryByRole('radiogroup')).toBeNull();
    const toggle = screen.queryByRole('radiogroup', { name: 'Everyday card: balance shown' });
    expect(toggle, 'switch on the page').not.toBeNull();
    await userEvent.click(within(toggle!).getByRole('radio', { name: 'With limit' }));
    expect(printed(root).textContent).toBe(balance('16800.00', 'UAH'));
    expect(text(root, '.side-bal-total')).toBe(total);
    expect(within(root).queryByRole('radiogroup')).toBeNull();
  });
});

// Row 99 (red): the big number on the card.
describe('SidebarBalances: the big number', () => {
  const NUMBER_KEY = 'moneyflow-sidebar-number';
  const BY_KIND = [
    { kind: 'bank', amount: '53625.00' },
    { kind: 'cash', amount: '1250.00' },
    { kind: 'investment', amount: '5000.00' },
    { kind: 'debt', amount: '2400.00' },
  ];
  const ACCOUNTS = [...SHOWN, DEBT, INVESTMENT];
  const resp = (total: Partial<AccountsData['total']> = {}) => data(ACCOUNTS, { by_kind: BY_KIND, ...total });
  const pickStored = (n: string) => localStorage.setItem(NUMBER_KEY, n);
  const card = (root: HTMLElement) => ({
    label: text(root, '.side-bal-label'),
    number: text(root, '.side-bal-total'),
    out: text(root, '.side-bal-out'),
  });
  const linkName = (root: HTMLElement) => within(root).getByRole('link').getAttribute('aria-label');

  async function pick(root: HTMLElement, name: string) {
    if (!screen.queryByRole('dialog')) await userEvent.click(chooseButton(root));
    const select = screen.queryByRole('combobox', { name: 'Big number' });
    expect(select, 'the "Big number" select').not.toBeNull();
    await userEvent.click(select as HTMLElement);
    await userEvent.click(screen.getByRole('option', { name }));
  }

  it.each([
    ['bank', 'Bank accounts', '53625.00'],
    ['cash', 'Cash', '1250.00'],
    ['investment', 'Investments', '5000.00'],
    ['debt', 'Owed to me', '2400.00'],
  ])('stored %s: the label, the number and the aria-label are its own', async (kind, name, value) => {
    pickStored(kind);
    const { root } = await show(data(ACCOUNTS, { by_kind: BY_KIND, currency: 'USD' }));
    const sum = balance(value, 'USD');
    expect(card(root)).toEqual({ label: name, number: sum, out: null });
    expect(linkName(root)).toBe('Accounts, ' + name.toLowerCase() + ' ' + sum);
  });

  it('going back to Total shows total.amount and the aria-label of today', async () => {
    pickStored('cash');
    const { root } = await show(resp({ left_out: ['p-bella'] }));
    await pick(root, 'Total');
    const sum = balance('57275.00', 'UAH');
    expect(card(root)).toEqual({ label: 'Total', number: sum, out: '1 not counted' });
    expect(linkName(root)).toBe('Accounts, total ' + sum + ', 1 not counted');
  });

  it('a kind missing in by_kind shows 0.00', async () => {
    pickStored('investment');
    const { root } = await show(resp({ by_kind: [{ kind: 'bank', amount: '53625.00' }] }));
    expect(card(root)).toEqual({ label: 'Investments', number: balance('0', 'UAH'), out: null });
  });

  it.each([
    ['bank', 'Bank accounts', '53625.00', 2],
    ['cash', 'Cash', '1250.00', 1],
    ['investment', 'Investments', '5000.00', 1],
    ['debt', 'Owed to me', '2400.00', 1],
  ])('%s counts only the left_out accounts of its kind', async (kind, name, value, n) => {
    pickStored(kind);
    const { root } = await show(resp({ left_out: ['b-main', 'b-usd', 'cash-1', 'i-1', 'p-bella'] }));
    expect(card(root).out).toBe(n + ' not counted');
    expect(linkName(root)).toBe('Accounts, ' + name.toLowerCase() + ' ' + balance(value, 'UAH') + ', ' + n + ' not counted');
  });

  it('a kind with nothing left out says nothing, though the total has some', async () => {
    pickStored('bank');
    const { root } = await show(resp({ left_out: ['p-bella', 'i-1'] }));
    expect(card(root).out).toBeNull();
    expect(linkName(root)).toBe('Accounts, bank accounts ' + balance('53625.00', 'UAH'));
  });

  it('the lines and "+N more" do not depend on the number', async () => {
    const total = await show(resp());
    const before = { names: names(total.root), more: text(total.root, '.side-bal-more') };
    total.unmount();
    pickStored('investment');
    const { root } = await show(resp());
    expect(card(root).label).toBe('Investments');
    expect({ names: names(root), more: text(root, '.side-bal-more') }).toEqual(before);
  });

  it('ticks do not move the number, and picking a number does not move the ticks', async () => {
    pickStored('bank');
    const { root } = await show(resp());
    await userEvent.click(chooseButton(root));
    const sum = balance('53625.00', 'UAH');
    await userEvent.click(screen.getByRole('checkbox', { name: 'Main card' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Bella' }));
    expect(card(root)).toEqual({ label: 'Bank accounts', number: sum, out: null });
    const shown = names(root);
    const ticks = () => screen.getAllByRole('checkbox').map((b) => (b as HTMLInputElement).checked);
    const ticked = ticks();
    await pick(root, 'Cash');
    expect(card(root).number).toBe(balance('1250.00', 'UAH'));
    expect(names(root)).toEqual(shown);
    expect(ticks()).toEqual(ticked);
  });

  it('a pick changes the card at once, keeps the panel open and stays after a remount', async () => {
    const first = await show(resp());
    await pick(first.root, 'Owed to me');
    const want = { label: 'Owed to me', number: balance('2400.00', 'UAH'), out: null };
    expect(card(first.root)).toEqual(want);
    expect(screen.queryByRole('dialog'), 'the panel').not.toBeNull();
    first.unmount();
    const second = await show(resp());
    expect(card(second.root)).toEqual(want);
  });
});

describe('SidebarBalances: the debts switch', () => {
  const BY_KIND = [
    { kind: 'cash', amount: '1250.00' },
    { kind: 'debt', amount: '2400.00' },
  ];
  const resp = (total: Partial<AccountsData['total']> = {}) => data([...SHOWN, DEBT], { by_kind: BY_KIND, ...total });
  const off = () => localStorage.setItem(WITH_DEBTS_KEY, '{"total":false}');
  const FULL = balance('57275.00', 'UAH');
  const REST = balance('54875.00', 'UAH');
  const linkName = (root: HTMLElement) => root.querySelector('.side-bal-link')?.getAttribute('aria-label');

  it('off: the sum minus debts, "without debts" and the same in the aria-label', async () => {
    off();
    const { root } = await show(resp({ left_out: ['b-main'] }));
    expect(text(root, '.side-bal-total')).toBe(REST);
    expect(text(root, '.side-bal-link .side-bal-without')).toBe('without debts');
    expect(linkName(root)).toBe('Accounts, total ' + REST + ' without debts, 1 not counted');
  });

  it('on: no "without debts", which off does show', async () => {
    off();
    const first = await show(resp());
    expect(text(first.root, '.side-bal-without')).toBe('without debts');
    first.unmount();
    localStorage.setItem(WITH_DEBTS_KEY, '{"total":true}');
    const { root } = await show(resp());
    expect(text(root, '.side-bal-total')).toBe(FULL);
    expect(text(root, '.side-bal-without')).toBeNull();
    expect(linkName(root)).toBe('Accounts, total ' + FULL);
  });

  it.each([
    ['debt', 'owed to me', '2400.00'],
    ['cash', 'cash', '1250.00'],
  ])('with %s chosen the switch changes nothing, though it does for Total', async (kind, label, value) => {
    off();
    const first = await show(resp());
    expect(text(first.root, '.side-bal-total')).toBe(REST);
    first.unmount();
    localStorage.setItem('moneyflow-sidebar-number', kind);
    const { root } = await show(resp());
    expect(text(root, '.side-bal-total')).toBe(balance(value, 'UAH'));
    expect(text(root, '.side-bal-without')).toBeNull();
    expect(linkName(root)).toBe('Accounts, ' + label + ' ' + balance(value, 'UAH'));
  });

  it('moving the switch on the page changes the sidebar at once', async () => {
    stubFetch(() => json(resp()));
    const view = render(
      <QueryClientProvider client={newClient()}>
        <MemoryRouter initialEntries={['/accounts']}>
          <SidebarBalances />
          <AccountsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const root = await block(view.container);
    await screen.findByTestId('debt-account');
    expect(text(root, '.side-bal-total')).toBe(FULL);
    const toggle = screen.queryByRole('switch', { name: 'Include owed to me' });
    expect(toggle, 'switch on the page').not.toBeNull();
    await userEvent.click(toggle!);
    expect(text(root, '.side-bal-total')).toBe(REST);
    expect(text(root, '.side-bal-without')).toBe('without debts');
    await userEvent.click(toggle!);
    expect(text(root, '.side-bal-total')).toBe(FULL);
    expect(text(root, '.side-bal-without')).toBeNull();
  });
});
