import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CategoriesScreen as CategoriesData } from '../api';
import { approx, money } from '../format';
import { CategoriesScreen } from './Categories';

// Inline fixture, mock names only. Every figure is distinct so a lookup cannot hit the wrong cell.
const DATA: CategoriesData = {
  month: '2099-02',
  categories: [
    {
      category: 'Food',
      subcategory_count: 3,
      spent: '1234.50',
      plan: '2000.00',
      count: 14,
      subcategories: [
        { subcategory: 'Groceries', spent: '800.25', plan: '1300.00', count: 9 },
        { subcategory: 'Markets', spent: '400.25', plan: '700.00', count: 4 },
        { subcategory: null, spent: '34.00', plan: '0.00', count: 1 },
      ],
    },
    { category: 'Rent', subcategory_count: 0, spent: '5555.00', plan: '6000.00', count: 2, subcategories: [] },
  ],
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
      <MemoryRouter initialEntries={['/categories' + search]}>
        <CategoriesScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const catCalls = (fn: ReturnType<typeof stubFetch>) =>
  fn.mock.calls.map((c) => new URL(String(c[0]), 'http://x')).filter((u) => u.pathname === '/api/categories');

const rows = (scope: HTMLElement) => within(scope).getAllByRole('row');
const rowWith = (scope: HTMLElement, text: string) =>
  rows(scope).find((r) => r.textContent?.includes(text)) as HTMLElement;
const cellTexts = (row: HTMLElement) => within(row).getAllByRole('cell').map((c) => c.textContent ?? '');
const subRow = (scope: HTMLElement, name: string) => within(scope).getByText(name).closest('tr, li') as HTMLElement;

const region = () => screen.findByRole('region', { name: 'Categories' });
const ok = () => stubFetch((u) => (u.startsWith('/api/categories') ? json(DATA) : json({}, 404)));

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

// Contract for the green step: h1 "Categories"; region named "Categories"; one row per category whose cells
// hold subcategory_count (text starts with the number), spent, plan, count; a <button type="button"
// aria-expanded> named by the category in its row; subcategory rows only while expanded, null shown as
// "No subcategory"; "Retry"; Currency toggle; GET /api/categories?month&currency (month omitted when no ?month=).
describe('CategoriesScreen states', () => {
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
    expect(await region()).toBeInTheDocument();
    expect(fetchFn).toHaveBeenCalledTimes(2);
  });

  it('shows the empty state when there are no categories', async () => {
    stubFetch(() => json({ month: '2099-02', categories: [] }));
    renderScreen();
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Categories' })).toBeNull();
  });
});

describe('CategoriesScreen layout', () => {
  it('renders the Categories heading (h1)', async () => {
    ok();
    renderScreen();
    expect(await screen.findByRole('heading', { level: 1, name: 'Categories' })).toBeInTheDocument();
  });

  it('renders a region named Categories', async () => {
    ok();
    renderScreen();
    expect(await region()).toBeInTheDocument();
  });

  it('shows subcategory_count, spent, plan and count on each category row', async () => {
    ok();
    renderScreen();
    const r = await region();
    for (const c of DATA.categories) {
      const cells = cellTexts(rowWith(r, c.category));
      expect(cells.some((t) => new RegExp('^' + c.subcategory_count + '\\b').test(t.trim()))).toBe(true);
      expect(cells).toContain(money(c.spent, 'UAH'));
      expect(cells).toContain(money(c.plan, 'UAH'));
      expect(cells).toContain(String(c.count));
    }
  });
});

describe('CategoriesScreen request', () => {
  it('?month=2099-02 requests that month', async () => {
    const fn = ok();
    renderScreen('?month=2099-02');
    await region();
    expect(catCalls(fn).some((u) => u.searchParams.get('month') === '2099-02')).toBe(true);
  });

  it('without ?month= the request omits month', async () => {
    const fn = ok();
    renderScreen();
    await region();
    const calls = catCalls(fn);
    expect(calls.length).toBeGreaterThanOrEqual(1);
    for (const u of calls) expect(u.searchParams.has('month')).toBe(false);
  });

  it('?currency=USD requests currency USD, and the default is UAH', async () => {
    const fn = ok();
    renderScreen('?currency=USD');
    await region();
    expect(catCalls(fn).some((u) => u.searchParams.get('currency') === 'USD')).toBe(true);
  });

  it('sends currency=UAH by default', async () => {
    const fn = ok();
    renderScreen();
    await region();
    expect(catCalls(fn).some((u) => u.searchParams.get('currency') === 'UAH')).toBe(true);
  });
});

describe('CategoriesScreen expand', () => {
  it('has a type=button toggle per category, collapsed by default, named by the category', async () => {
    ok();
    renderScreen();
    const r = await region();
    for (const c of DATA.categories) {
      const b = within(r).getByRole('button', { name: new RegExp(c.category) });
      expect(b).toHaveAttribute('type', 'button');
      expect(b).toHaveAttribute('aria-expanded', 'false');
    }
    expect(within(r).queryByText('Groceries')).toBeNull();
  });

  it('expands on click to that category subcategory rows (spent, plan, count), collapses on a second click', async () => {
    ok();
    renderScreen();
    const r = await region();
    const toggle = within(r).getByRole('button', { name: /Food/ });
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    const g = subRow(r, 'Groceries');
    expect(g.textContent).toContain(money('800.25', 'UAH'));
    expect(g.textContent).toContain(money('1300.00', 'UAH'));
    expect(g.textContent).toContain('9');
    expect(subRow(r, 'Markets').textContent).toContain(money('400.25', 'UAH'));
    expect(within(r).getByRole('button', { name: /Rent/ })).toHaveAttribute('aria-expanded', 'false');
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(within(r).queryByText('Groceries')).toBeNull();
    expect(within(r).queryByText('Markets')).toBeNull();
  });

  it('shows a null subcategory as "No subcategory"', async () => {
    ok();
    renderScreen();
    const r = await region();
    expect(within(r).queryByText('No subcategory')).toBeNull();
    await userEvent.click(within(r).getByRole('button', { name: /Food/ }));
    const n = subRow(r, 'No subcategory');
    expect(n.textContent).toContain(money('34.00', 'UAH'));
  });
});

describe('CategoriesScreen currency marks', () => {
  it('prefixes ≈ on plan only in ALL, category and subcategory rows; spent never', async () => {
    ok();
    renderScreen('?currency=ALL');
    const r = await region();
    const food = cellTexts(rowWith(r, 'Food'));
    expect(food).toContain(approx(money('2000.00', 'ALL')));
    expect(food).toContain(money('1234.50', 'ALL')); // spent, no ≈
    await userEvent.click(within(r).getByRole('button', { name: /Food/ }));
    const m = subRow(r, 'Markets').textContent as string;
    expect(m).toContain(approx(money('700.00', 'ALL')));
    expect(m).toContain(money('400.25', 'ALL'));
    // every plan figure: 2 categories + 3 subcategories; nothing else carries ≈
    expect(r.textContent?.split('≈').length).toBe(5 + 1);
  });

  it('shows no ≈ in UAH or USD', async () => {
    ok();
    const first = renderScreen();
    const r = await region();
    await userEvent.click(within(r).getByRole('button', { name: /Food/ }));
    expect(subRow(r, 'Markets').textContent).toContain(money('700.00', 'UAH')); // positive control
    expect(document.body.textContent).not.toContain('≈');
    first.unmount();
    renderScreen('?currency=USD');
    const r2 = await region();
    expect(rowWith(r2, 'Food').textContent).toContain(money('2000.00', 'USD'));
    expect(document.body.textContent).not.toContain('≈');
  });
});

describe('CategoriesScreen is read-only', () => {
  it('has no write controls: only expand toggles and the currency toggle are buttons', async () => {
    ok();
    const { container } = renderScreen();
    const r = await region();
    // MonthSelect (a select) is allowed by the T4 ruling, so select is not asserted absent
    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input, textarea')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(screen.queryAllByRole('button', { name: /save|delete|edit|add|new|change/i })).toHaveLength(0);
    const toggles = within(r).getAllByRole('button');
    expect(toggles).toHaveLength(DATA.categories.length);
    for (const t of toggles) expect(t).toHaveAttribute('aria-expanded');
  });
});
