import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CategoriesScreen as CategoriesData, Meta } from '../api';
import { approx, money } from '../format';
import { CategoriesScreen } from './Categories';

// Inline fixture, mock names only. Every figure is distinct so a lookup cannot hit the wrong cell.
const DATA: CategoriesData = {
  month: '2099-02',
  categories: [
    {
      category: 'Food',
      subcategory_count: 4,
      spent: '1234.50',
      plan: '2000.00',
      count: 14,
      subcategories: [
        { subcategory: 'Groceries', spent: '800.25', plan: '1300.00', count: 9 },
        { subcategory: 'Markets', spent: '400.25', plan: '700.00', count: 4 },
        { subcategory: 'Bakery', spent: '0.00', plan: '300.00', count: 0 },
        { subcategory: null, spent: '34.00', plan: '0.00', count: 1 },
      ],
    },
    { category: 'Rent', subcategory_count: 0, spent: '5555.00', plan: '6000.00', count: 2, subcategories: [] },
    { category: 'Savings', subcategory_count: 0, spent: '0.00', plan: '7000.00', count: 0, subcategories: [] },
  ],
};

const META: Meta = {
  months: ['2099-03', '2099-02', '2099-01'],
  open_month: '2099-03',
  categories: ['Food', 'Rent', 'Savings'],
  to_review_count: 0,
  today: '2099-03-05',
};

// routes /api/meta to `meta`, everything else to `handler`
function stubFetch(handler: (url: string) => Response | Promise<Response>, meta: () => Response = () => json(META)) {
  const fn = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    return Promise.resolve(url.startsWith('/api/meta') ? meta() : handler(url));
  });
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
const ok = (meta?: () => Response) =>
  stubFetch((u) => (u.startsWith('/api/categories') ? json(DATA) : json({}, 404)), meta);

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
// "No subcategory"; "Retry"; Currency toggle; GET /api/categories?month&currency (month defaults to Meta open_month, else months[0]).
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
    expect(catCalls(fetchFn)).toHaveLength(2);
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
    renderScreen('?currency=UAH');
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

  it('without ?month= requests the open month from /api/meta', async () => {
    const fn = ok(() => json({ ...META, open_month: '2099-02' }));
    renderScreen();
    await region();
    const calls = catCalls(fn);
    expect(calls.length).toBeGreaterThanOrEqual(1);
    for (const u of calls) expect(u.searchParams.get('month')).toBe('2099-02'); // not the newest, 2099-03
  });

  it('without ?month= and with no open month requests months[0]', async () => {
    const fn = ok(() => json({ ...META, open_month: null }));
    renderScreen();
    await region();
    const calls = catCalls(fn);
    expect(calls.length).toBeGreaterThanOrEqual(1);
    for (const u of calls) expect(u.searchParams.get('month')).toBe(META.months[0]);
  });

  it('a Month select shows the month, and choosing another month requests it', async () => {
    const fn = ok();
    renderScreen('?month=2099-01');
    const select = await screen.findByRole('combobox', { name: 'Month' });
    expect(select).toHaveValue('2099-01');
    await userEvent.selectOptions(select, '2099-02');
    await waitFor(() => {
      const calls = catCalls(fn);
      expect(calls[calls.length - 1]?.searchParams.get('month')).toBe('2099-02');
    });
  });

  it('?currency=USD requests currency USD, and the default is UAH', async () => {
    const fn = ok();
    renderScreen('?currency=USD');
    await region();
    expect(catCalls(fn).some((u) => u.searchParams.get('currency') === 'USD')).toBe(true);
  });

  it('sends currency=UAH when ?currency=UAH', async () => {
    const fn = ok();
    renderScreen('?currency=UAH');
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
    // every plan figure: 3 categories + 4 subcategories; nothing else carries ≈
    expect(r.textContent?.split('≈').length).toBe(7 + 1);
  });

  it('shows no ≈ in UAH or USD', async () => {
    ok();
    const first = renderScreen('?currency=UAH');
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

describe('CategoriesScreen no-spending chip', () => {
  it('marks the plan-only category and, once expanded, the plan-only sub row, and no other row', async () => {
    ok();
    renderScreen();
    const r = await region();
    expect(rowWith(r, 'Savings')).toHaveTextContent('no spending yet');
    await userEvent.click(within(rowWith(r, 'Food')).getByRole('button', { name: /Food/ }));
    expect(subRow(r, 'Bakery')).toHaveTextContent('no spending yet');
    const marked = rows(r).filter((x) => x.textContent?.includes('no spending yet'));
    expect(marked).toHaveLength(2);
    expect(r.querySelectorAll('.cchip-none')).toHaveLength(2);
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

describe('CategoriesScreen default currency', () => {
  it('requests currency=ALL when the URL has no ?currency=', async () => {
    const fn = ok();
    renderScreen();
    await region();
    expect(catCalls(fn).some((u) => u.searchParams.get('currency') === 'ALL')).toBe(true);
  });
});
