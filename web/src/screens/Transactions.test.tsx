import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../palette.fixture.json';
import type { Meta, TransactionsScreen as TxData, TxRow } from '../api';
import { money, setBaseCurrency } from '../format';
import metaMock from '../mocks/meta.json';
import txUah from '../mocks/transactions.json';
import { listOptions, pickOption } from '../test/select';
import { TransactionsScreen } from './Transactions';

const META = metaMock as unknown as Meta;
const UAH = txUah as unknown as TxData;

function leafText(text: string) {
  // smallest element whose whole text is exactly `text`
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent?.trim() === text &&
    !Array.from(el.children).some((c) => c.textContent?.trim() === text);
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

type Handlers = { meta?: () => Response; tx?: (url: string) => Response };

// routes by URL: /api/meta and /api/transactions
function stubFetch(h: Handlers = {}) {
  const fn = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith('/api/meta')) return Promise.resolve((h.meta ?? (() => json(META)))());
    if (url.startsWith('/api/transactions')) return Promise.resolve((h.tx ?? (() => json(UAH)))(url));
    return Promise.reject(new Error('unexpected url ' + url));
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const txUrls = (fn: ReturnType<typeof stubFetch>) =>
  fn.mock.calls.map((c) => String(c[0])).filter((u) => u.startsWith('/api/transactions'));
const lastTx = (fn: ReturnType<typeof stubFetch>) => {
  const urls = txUrls(fn);
  return new URL(urls[urls.length - 1] ?? '/none', 'http://x');
};

function Where() {
  const l = useLocation();
  return <output data-testid="where">{l.search}</output>;
}

function renderScreen(search = '') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/transactions' + search]}>
        <TransactionsScreen />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
const where = () => new URLSearchParams(screen.getByTestId('where').textContent ?? '');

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

afterEach(() => vi.unstubAllGlobals());
beforeEach(() => {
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

// Label texts the green step must use: heading "Transactions" (h1); selects named "Month" and
// "Category" (first option "All categories"); a searchbox named "Search" inside a form role=search;
// region "To review" with a count pill whose whole text is the row count; one region per group named
// "Category › Subcategory" (just "Category" when subcategory is null) holding the group count and
// total as leaf texts; "Retry"; empty copy "Nothing here yet" (QueryState).
describe('TransactionsScreen currency toggle', () => {
  it('renders the Currency toggle in the screen', async () => {
    stubFetch();
    renderScreen();
    expect(await screen.findByRole('group', { name: 'Currency' })).toBeInTheDocument();
  });
});

describe('TransactionsScreen states', () => {
  it('counts a single transaction in the singular', async () => {
    const group = UAH.groups[0]!;
    const one: TxData = { ...UAH, to_review: [], groups: [{ ...group, count: 1, rows: group.rows.slice(0, 1) }] };
    stubFetch({ tx: () => json(one) });
    renderScreen();
    expect(await screen.findByText(/· 1 transaction/)).toHaveTextContent(/· 1 transaction$/);
  });

  it('shows the empty state when meta has no months', async () => {
    stubFetch({ meta: () => json({ ...META, months: [], open_month: null }) });
    renderScreen();
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument();
    expect(screen.queryByText('Loading…')).toBeNull();
  });

  it('renders the Transactions heading even when the fetch fails', async () => {
    stubFetch({ meta: () => json({ detail: 'down' }, 503) });
    renderScreen();
    expect(await screen.findByRole('heading', { level: 1, name: 'Transactions' })).toBeInTheDocument();
    await screen.findByText('down');
    expect(screen.getByRole('heading', { level: 1, name: 'Transactions' })).toBeInTheDocument();
  });

  it('shows the loading state while the fetch is pending', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => undefined)));
    renderScreen();
    expect(screen.getByText('Loading…').closest('[role="status"]')).not.toBeNull();
  });

  it('shows the error and a Retry button on HTTP 503, and refetches on click', async () => {
    let calls = 0;
    const fn = stubFetch({
      tx: () => {
        calls += 1;
        return calls === 1 ? json({ detail: 'store unavailable' }, 503) : json(UAH);
      },
    });
    renderScreen();
    expect(await screen.findByText('store unavailable')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('region', { name: 'To review' })).toBeInTheDocument();
    expect(txUrls(fn)).toHaveLength(2);
  });

  it('shows the empty copy when groups and to_review are both empty', async () => {
    stubFetch({ tx: () => json({ month: '2099-01', not_counted: [], to_review: [], groups: [] }) });
    renderScreen();
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument();
  });
});

describe('TransactionsScreen URL drives the query', () => {
  it.each([
    ['month', '2098-12'],
    ['category', 'Rent'],
    ['text', 'market'],
    ['currency', 'USD'],
  ])('sends ?%s=%s in the /api/transactions request', async (key, value) => {
    const fn = stubFetch();
    renderScreen('?' + key + '=' + value);
    await waitFor(() => expect(txUrls(fn).length).toBeGreaterThanOrEqual(1));
    expect(lastTx(fn).searchParams.get(key)).toBe(value);
  });

  it('without ?month= sends the open month from meta, even when it is not the newest', async () => {
    const fn = stubFetch({ meta: () => json({ ...META, open_month: '2098-12' }) });
    renderScreen();
    await waitFor(() => expect(txUrls(fn).length).toBeGreaterThanOrEqual(1));
    expect(lastTx(fn).searchParams.get('month')).toBe('2098-12');
  });

  it('without ?month= and with no open month sends the newest month from meta', async () => {
    const fn = stubFetch({ meta: () => json({ ...META, open_month: null }) });
    renderScreen();
    await waitFor(() => expect(txUrls(fn).length).toBeGreaterThanOrEqual(1));
    expect(lastTx(fn).searchParams.get('month')).toBe(META.months[0]);
  });

  it('changing the Month select updates the URL and the request', async () => {
    const fn = stubFetch();
    renderScreen('?month=2099-01');
    const select = await screen.findByRole('combobox', { name: 'Month' });
    await pickOption(userEvent, select, '2098-12');
    expect(where().get('month')).toBe('2098-12');
    await waitFor(() => expect(lastTx(fn).searchParams.get('month')).toBe('2098-12'));
  });

  it('changing the Category select updates the URL and request; All categories removes the param', async () => {
    const fn = stubFetch();
    renderScreen('?month=2099-01');
    const select = await screen.findByRole('combobox', { name: 'Category' });
    expect((await listOptions(userEvent, select))[0]).toBe('All categories');
    await pickOption(userEvent, select, 'Rent');
    expect(where().get('category')).toBe('Rent');
    await waitFor(() => expect(lastTx(fn).searchParams.get('category')).toBe('Rent'));
    await pickOption(userEvent, screen.getByRole('combobox', { name: 'Category' }), 'All categories');
    expect(where().has('category')).toBe(false);
    await waitFor(() => expect(lastTx(fn).searchParams.has('category')).toBe(false));
  });
});

describe('TransactionsScreen search', () => {
  it('sends text= on submit (Enter) and not while typing', async () => {
    const fn = stubFetch();
    renderScreen('?month=2099-01');
    const box = await screen.findByRole('searchbox', { name: 'Search' });
    await waitFor(() => expect(txUrls(fn).length).toBeGreaterThanOrEqual(1));
    await userEvent.type(box, 'market');
    const before = txUrls(fn).length;
    expect(where().has('text')).toBe(false);
    expect(txUrls(fn)).toHaveLength(before);
    expect(txUrls(fn).some((u) => u.includes('text='))).toBe(false);
    await userEvent.type(box, '{Enter}');
    expect(where().get('text')).toBe('market');
    await waitFor(() => expect(lastTx(fn).searchParams.get('text')).toBe('market'));
  });

  it('submitting empty text removes the text param', async () => {
    const fn = stubFetch();
    renderScreen('?month=2099-01&text=market');
    const box = await screen.findByRole('searchbox', { name: 'Search' });
    await userEvent.clear(box);
    await userEvent.type(box, '{Enter}');
    expect(where().has('text')).toBe(false);
    await waitFor(() => expect(lastTx(fn).searchParams.has('text')).toBe(false));
  });

  it('shows the ?text= value in the search box on mount', async () => {
    stubFetch();
    renderScreen('?month=2099-01&text=market');
    expect(await screen.findByRole('searchbox', { name: 'Search' })).toHaveValue('market');
  });

  it('shows the new ?text= value after in-app navigation (the box remounts via key={text})', async () => {
    stubFetch();
    function Nav() {
      const navigate = useNavigate();
      return (
        <button type="button" onClick={() => navigate('/transactions?month=2099-01&text=second')}>
          go
        </button>
      );
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/transactions?month=2099-01&text=first']}>
          <TransactionsScreen />
          <Nav />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole('searchbox', { name: 'Search' })).toHaveValue('first');
    await userEvent.click(screen.getByRole('button', { name: 'go' }));
    await waitFor(() => expect(screen.getByRole('searchbox', { name: 'Search' })).toHaveValue('second'));
  });
});

describe('TransactionsScreen content', () => {
  it('shows To review with a count pill equal to the number of to_review rows', async () => {
    const data: TxData = {
      ...UAH,
      to_review: [row('r1', { category: null, subcategory: null }), row('r2', { category: null, subcategory: null }), row('r3', { category: null, subcategory: null })],
    };
    stubFetch({ tx: () => json(data) });
    renderScreen('?month=2099-01');
    const panel = await screen.findByRole('region', { name: 'To review' });
    expect(within(panel).getByText(leafText('3'))).toBeInTheDocument();
  });

  it('hides To review when to_review is empty', async () => {
    stubFetch({ tx: () => json({ ...UAH, to_review: [] }) });
    renderScreen('?month=2099-01');
    await screen.findByRole('region', { name: 'Food Groceries' });
    expect(screen.queryByRole('region', { name: 'To review' })).toBeNull();
  });

  it('groups by Category › Subcategory with the count and total exactly as given by the API', async () => {
    // count and total deliberately disagree with the rows: the SPA must not compute them
    const data: TxData = {
      month: '2099-01',
      not_counted: [],
      to_review: [],
      groups: [
        { category: 'Food', subcategory: 'Groceries', count: 7, total: '-777.00', rows: [row('g1')] },
        { category: 'Rent', subcategory: null, count: 4, total: '-444.00', rows: [row('g2', { category: 'Rent', subcategory: null })] },
      ],
    };
    stubFetch({ tx: () => json(data) });
    renderScreen('?month=2099-01');
    const food = await screen.findByRole('region', { name: 'Food Groceries' });
    expect(within(food).getByText(leafText('7'))).toBeInTheDocument();
    expect(within(food).getByText(leafText(money('-777.00', 'UAH')))).toBeInTheDocument();
    const rent = screen.getByRole('region', { name: 'Rent' });
    expect(within(rent).getByText(leafText('4'))).toBeInTheDocument();
    expect(within(rent).getByText(leafText(money('-444.00', 'UAH')))).toBeInTheDocument();
  });

  it('shows amount_uah per row in ALL', async () => {
    const data: TxData = {
      month: '2099-01',
      not_counted: [],
      to_review: [],
      groups: [
        { category: 'Food', subcategory: 'Groceries', count: 1, total: '-410.00', rows: [row('a1', { amount: '-10.00', currency: 'USD', amount_uah: '-410.00' })] },
      ],
    };
    stubFetch({ tx: () => json(data) });
    renderScreen('?month=2099-01&currency=ALL');
    const grp = await screen.findByRole('region', { name: 'Food Groceries' });
    const r = within(grp).getByText('Row a1').closest('tr') as HTMLElement;
    expect(r.textContent).toContain(money('-410.00', 'ALL'));
    expect(r.textContent).not.toContain(money('-10.00', 'ALL'));
  });

  it('shows amount (not amount_uah) per row in UAH', async () => {
    const data: TxData = {
      month: '2099-01',
      not_counted: [],
      to_review: [],
      groups: [
        { category: 'Food', subcategory: 'Groceries', count: 1, total: '-120.50', rows: [row('u1', { amount: '-120.50', amount_uah: '-999.00' })] },
      ],
    };
    stubFetch({ tx: () => json(data) });
    renderScreen('?month=2099-01&currency=UAH');
    const grp = await screen.findByRole('region', { name: 'Food Groceries' });
    const r = within(grp).getByText('Row u1').closest('tr') as HTMLElement;
    expect(r.textContent).toContain(money('-120.50', 'UAH'));
    expect(r.textContent).not.toContain(money('-999.00', 'UAH'));
  });
});

describe('TransactionsScreen writes only through the per-row editor (MF-31/T5)', () => {
  it('has no write controls beyond its one search form and the Edit category buttons', async () => {
    stubFetch();
    const { container } = renderScreen('?month=2099-01');
    expect(await screen.findByRole('searchbox')).toBeInTheDocument();
    const forms = container.querySelectorAll('form');
    expect(forms).toHaveLength(1);
    expect(screen.getAllByRole('search')).toHaveLength(1);
    expect(forms[0]).toHaveAttribute('role', 'search');
    expect(screen.getAllByRole('searchbox')).toHaveLength(1);
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(container.querySelectorAll('textarea')).toHaveLength(0);
    const writeButtons = screen.queryAllByRole('button', { name: /save|delete|edit|add|new|change/i });
    // T8/C8: a clickable row is role=button, its name holds the pencil's label; the row itself is not a write control
    expect(writeButtons.filter((b) => b.tagName !== 'TR' && b.getAttribute('aria-label') !== 'Edit category')).toHaveLength(0);
  });
});

describe('TransactionsScreen default currency', () => {
  it('requests /api/transactions with currency=ALL when the URL has no ?currency=', async () => {
    const fn = stubFetch();
    renderScreen('?month=2099-01');
    await waitFor(() => expect(txUrls(fn).length).toBeGreaterThanOrEqual(1));
    expect(lastTx(fn).searchParams.get('currency')).toBe('ALL');
  });
});

const NONE = 'var(--cat-none)';
const FOOD = fixture.presets[2] as string;
const FD = (fixture.derived as Record<string, Record<string, string>>)[FOOD] as Record<string, string>;
const prop = (el: Element | null | undefined, p: string): string =>
  el ? (el as HTMLElement).style.getPropertyValue(p) || '(unset)' : '(missing element)';
const pairOf = (el: Element | null | undefined): string[] => [prop(el, '--cat-l'), prop(el, '--cat-d')];
const VARS = ['--cat-l', '--cat-d', '--cat-over-l', '--cat-over-d', '--cat-tint-l', '--cat-tint-d', '--cat-ink-l', '--cat-ink-d'];
const allVars = (el: Element | null | undefined): Record<string, string> =>
  Object.fromEntries(VARS.map((p) => [p, el ? (el as HTMLElement).style.getPropertyValue(p) : '(missing element)']));
const EXPECT_FOOD: Record<string, string> = {
  '--cat-l': FOOD,
  '--cat-d': FD.dBase as string,
  '--cat-over-l': FD.lOver as string,
  '--cat-over-d': FD.lOver as string,
  '--cat-tint-l': FD.lTint as string,
  '--cat-tint-d': FD.dTint as string,
  '--cat-ink-l': FD.lStrong as string,
  '--cat-ink-d': FD.dStrong as string,
};
const EXPECT_NONE: Record<string, string> = Object.fromEntries(VARS.map((p) => [p, p === '--cat-l' || p === '--cat-d' ? NONE : '']));

describe('TransactionsScreen group colours (MF-15/T3)', () => {
  const colours = { ...META, category_colours: { Food: fixture.presets[2] as string } } as Meta;
  const grp = UAH.groups[0] as TxData['groups'][number];
  const DATA_C = {
    ...UAH,
    groups: [
      { ...grp, category: 'Food', subcategory: 'Groceries' },
      { ...grp, category: 'Kids', subcategory: null },
    ],
  } as TxData;
  const dotOf = async (name: string) => {
    const region = await screen.findByRole('region', { name });
    return region.querySelector('.cat-dot');
  };

  it('puts a cat-dot before the group label: Food in its colour', async () => {
    stubFetch({ meta: () => json(colours), tx: () => json(DATA_C) });
    renderScreen();
    await waitFor(async () => expect(pairOf(await dotOf('Food Groceries'))).toEqual([FOOD, FD.dBase]));
    expect(allVars(await dotOf('Food Groceries'))).toEqual(EXPECT_FOOD);
  });

  it('uses the fallback for a category without a colour', async () => {
    stubFetch({ meta: () => json(colours), tx: () => json(DATA_C) });
    renderScreen();
    await waitFor(async () => expect(pairOf(await dotOf('Kids'))).toEqual([NONE, NONE]));
    expect(allVars(await dotOf('Kids'))).toEqual(EXPECT_NONE);
  });
});

describe('an old ?currency=USD with base EUR (MF-50/T5 A5)', () => {
  afterEach(() => {
    setBaseCurrency('UAH');
    localStorage.clear();
  });

  it('asks for /api/transactions in the ALL view', async () => {
    setBaseCurrency('EUR');
    const fn = vi.fn((input: RequestInfo | URL) =>
      String(input) === '/api/meta'
        ? Promise.resolve(new Response(JSON.stringify(metaMock), { headers: { 'content-type': 'application/json' } }))
        : new Promise<Response>(() => undefined),
    );
    vi.stubGlobal('fetch', fn);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/transactions?currency=USD']}>
          <TransactionsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).startsWith('/api/transactions'))).toBe(true));
    const urls = fn.mock.calls.map((c) => String(c[0])).filter((u) => u.startsWith('/api/transactions'));
    expect(urls.filter((u) => u.includes('currency=USD'))).toEqual([]);
  });
});
