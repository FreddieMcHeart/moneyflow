import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PlanScreen as PlanData } from '../api';
import { approx, money } from '../format';
import { PlanScreen } from './Plan';

const cell = (month: string, amount: string) => ({ month, amount });

// Inline fixture. Total is deliberately NOT the sum of the categories (1000 + 300 != 7777).
const DATA: PlanData = {
  months: ['2099-01', '2099-02', '2099-03'],
  categories: [
    {
      category: 'Food',
      cells: [cell('2099-01', '1000.00'), cell('2099-02', '1100.50'), cell('2099-03', '1200.00')],
      subcategories: [
        { subcategory: 'Groceries', cells: [cell('2099-01', '800.00'), cell('2099-02', '850.25'), cell('2099-03', '900.00')] },
        { subcategory: 'Markets', cells: [cell('2099-01', '200.00'), cell('2099-02', '250.25'), cell('2099-03', '300.00')] },
      ],
    },
    {
      category: 'Rent',
      cells: [cell('2099-01', '300.00'), cell('2099-03', '320.00')], // 2099-02 missing
      subcategories: [],
    },
  ],
  total: [cell('2099-01', '7777.00'), cell('2099-02', '8888.00'), cell('2099-03', '9999.00')],
};

function stubFetch(handler: (url: string) => Response | Promise<Response>) {
  const fn = vi.fn((input: RequestInfo | URL) => Promise.resolve(handler(String(input))));
  vi.stubGlobal('fetch', fn);
  return fn;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

function renderScreen(search = '') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/plan' + search]}>
        <PlanScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const bodyRows = (scope: HTMLElement) =>
  within(scope)
    .getAllByRole('row')
    .filter((r) => within(r).queryAllByRole('columnheader').length === 0);

const rowWith = (scope: HTMLElement, text: string) =>
  bodyRows(scope).find((r) => r.textContent?.includes(text)) as HTMLElement;

const grid = () => screen.findByRole('region', { name: 'Plan ahead' });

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

// Contract for the green step: heading "Plan" (h1); region named "Plan ahead" holding a table;
// one columnheader per month; one body row per category whose first cell holds a toggle button
// (name contains the category, aria-expanded false/true); subcategory rows only while expanded;
// a body row whose text includes "Total"; missing cell "—"; "Retry"; Currency toggle group.
describe('PlanScreen states', () => {
  it('shows the loading state while the fetch is pending', () => {
    stubFetch(() => new Promise<Response>(() => undefined) as unknown as Response);
    renderScreen();
    expect(screen.getByRole('status')).toHaveTextContent('Loading…');
  });

  it('shows the error and a Retry button on HTTP 503, and refetches on click', async () => {
    let calls = 0;
    const fetchFn = stubFetch(() => {
      calls += 1;
      return calls === 1 ? json({ detail: 'store unavailable' }, 503) : json(DATA);
    });
    renderScreen();
    expect(await screen.findByText('store unavailable')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await grid()).toBeInTheDocument();
    expect(fetchFn).toHaveBeenCalledTimes(2);
  });

  it('shows the empty state when there are no categories', async () => {
    stubFetch(() => json({ months: [], categories: [], total: [] }));
    renderScreen();
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Plan ahead' })).toBeNull();
  });
});

describe('PlanScreen grid', () => {
  it('renders the Plan heading and a Currency toggle', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    expect(await screen.findByRole('heading', { level: 1, name: 'Plan' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Currency' })).toBeInTheDocument();
  });

  it('has one column header per month in data.months, after the Category column', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    const headers = within(g).getAllByRole('columnheader').map((h) => h.textContent);
    expect(headers).toEqual(['Category', ...DATA.months]);
  });

  it('has one row per category with its cells formatted as money', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    const rows = bodyRows(g).filter((r) => !r.textContent?.includes('Total'));
    expect(rows).toHaveLength(DATA.categories.length);
    for (const c of DATA.categories) {
      const row = rowWith(g, c.category);
      expect(row).toBeDefined();
      for (const x of c.cells) expect(row.textContent).toContain(money(x.amount, 'UAH'));
    }
  });

  it('shows — for a month with no cell, and only there', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    const rent = within(rowWith(g, 'Rent')).getAllByRole('cell');
    expect(rent.filter((c) => c.textContent === '—')).toHaveLength(1);
    const food = within(rowWith(g, 'Food')).getAllByRole('cell');
    expect(food.filter((c) => c.textContent === '—')).toHaveLength(0);
  });

  it('shows the Total row from data.total, not a client sum', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    const total = rowWith(g, 'Total');
    expect(total).toBeDefined();
    for (const x of DATA.total) expect(total.textContent).toContain(money(x.amount, 'UAH'));
    expect(total.textContent).not.toContain(money('1300.00', 'UAH')); // the 2099-01 sum of the categories
  });
});

describe('PlanScreen subcategory toggle', () => {
  it('has a toggle button per category, collapsed by default, subcategory rows hidden', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    for (const c of DATA.categories) {
      expect(within(g).getByRole('button', { name: new RegExp(c.category) })).toHaveAttribute('aria-expanded', 'false');
    }
    expect(within(g).queryByText('Groceries')).toBeNull();
    expect(within(g).queryByText('Markets')).toBeNull();
  });

  it('expands on click to show that category subcategory rows, and hides them on a second click', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    const toggle = within(g).getByRole('button', { name: /Food/ });
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    const groceries = within(g).getByText('Groceries').closest('tr') as HTMLElement;
    expect(groceries.textContent).toContain(money('850.25', 'UAH'));
    expect(within(g).getByText('Markets')).toBeInTheDocument();
    expect(within(g).getByRole('button', { name: /Rent/ })).toHaveAttribute('aria-expanded', 'false');
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(within(g).queryByText('Groceries')).toBeNull();
    expect(within(g).queryByText('Markets')).toBeNull();
  });

  it('renders a null subcategory as "No subcategory", one row per null entry', async () => {
    const withNulls = {
      months: ['2099-01'],
      categories: [
        {
          category: 'Gadgets',
          cells: [cell('2099-01', '500.00')],
          subcategories: [
            { subcategory: null, cells: [cell('2099-01', '100.00')] },
            { subcategory: null, cells: [cell('2099-01', '150.00')] },
            { subcategory: 'Phones', cells: [cell('2099-01', '250.00')] },
          ],
        },
      ],
      total: [cell('2099-01', '500.00')],
    };
    stubFetch(() => json(withNulls));
    renderScreen();
    const g = await grid();
    await userEvent.click(within(g).getByRole('button', { name: /Gadgets/ }));
    expect(within(g).getAllByText('No subcategory')).toHaveLength(2);
    expect(within(g).getByText('Phones')).toBeInTheDocument();
  });
});

describe('PlanScreen currency', () => {
  it('sends currency=UAH when ?currency=UAH', async () => {
    const fetchFn = stubFetch(() => json(DATA));
    renderScreen('?currency=UAH');
    await grid();
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/plan') && u.includes('currency=UAH'))).toBe(true);
  });

  it('sends currency=USD when ?currency=USD and formats in dollars without ≈', async () => {
    const fetchFn = stubFetch(() => json(DATA));
    renderScreen('?currency=USD');
    const g = await grid();
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/plan') && u.includes('currency=USD'))).toBe(true);
    expect(rowWith(g, 'Food').textContent).toContain(money('1000.00', 'USD'));
    expect(document.body.textContent).not.toContain('≈');
  });

  it('prefixes ≈ on every plan figure in ALL, Total included, subcategory rows too', async () => {
    stubFetch(() => json(DATA));
    renderScreen('?currency=ALL');
    const g = await grid();
    const figures = DATA.categories.reduce((n, c) => n + c.cells.length, 0) + DATA.total.length;
    expect(g.textContent?.split('≈').length).toBe(figures + 1); // category rows + Total, collapsed
    expect(rowWith(g, 'Total').textContent).toContain(approx(money('7777.00', 'ALL')));
    expect(rowWith(g, 'Food').textContent).toContain(approx(money('1000.00', 'ALL')));
    await userEvent.click(within(g).getByRole('button', { name: /Food/ }));
    const markets = within(g).getByText('Markets').closest('tr') as HTMLElement;
    expect(markets.textContent).toContain(approx(money('250.25', 'ALL')));
  });

  it('shows no ≈ in UAH, Total and expanded subcategories included', async () => {
    stubFetch(() => json(DATA));
    renderScreen('?currency=UAH');
    const g = await grid();
    expect(rowWith(g, 'Total').textContent).toContain(money('7777.00', 'UAH')); // positive control
    await userEvent.click(within(g).getByRole('button', { name: /Food/ }));
    expect(document.body.textContent).not.toContain('≈');
  });
});

describe('PlanScreen is read-only', () => {
  it('has no write controls: only toggles and the currency toggle are buttons', async () => {
    stubFetch(() => json(DATA));
    const { container } = renderScreen();
    const g = await grid();
    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input, textarea, select')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(screen.queryAllByRole('button', { name: /save|delete|edit|add|new|change/i })).toHaveLength(0);
    const toggles = within(g).getAllByRole('button');
    expect(toggles).toHaveLength(DATA.categories.length);
    for (const t of toggles) expect(t).toHaveAttribute('aria-expanded');
  });
});

describe('PlanScreen default currency', () => {
  it('requests /api/plan with currency=ALL when the URL has no ?currency=', async () => {
    const fetchFn = stubFetch(() => json(DATA));
    renderScreen();
    await grid();
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/plan') && u.includes('currency=ALL'))).toBe(true);
  });
});
