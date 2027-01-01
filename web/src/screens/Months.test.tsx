import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import type { ReactElement } from 'react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../palette.fixture.json';
import type { MonthsScreen as MonthsData } from '../api';
import { approx, money, setBaseCurrency } from '../format';
import monthsAll from '../mocks/months.ALL.json';
import monthsUah from '../mocks/months.json';
import { MonthsScreen } from './Months';

const UAH = monthsUah as unknown as MonthsData;
const ALL = monthsAll as unknown as MonthsData;

function leafText(text: string) {
  // smallest element whose whole text is exactly `text`
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent?.trim() === text &&
    !Array.from(el.children).some((c) => c.textContent?.trim() === text);
}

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
      <MemoryRouter initialEntries={['/months' + search]}>
        <MonthsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const rowOf = (scope: HTMLElement, text: string) =>
  within(scope)
    .getAllByRole('row')
    .find((r) => within(r).queryByText(leafText(text)) !== null) as HTMLElement;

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

// Label texts the green step must use: heading "Months" (h1); regions named "Averages", "Overview",
// "History"; stat labels Income / Plan / Spent / Balance; chips "Open" / "Closed"; "N days left";
// history toggle buttons Spent / Plan / Count (aria-pressed); missing cell "—"; "Retry".
describe('MonthsScreen (fetch through react-query, QueryState)', () => {
  it('shows the loading state while the fetch is pending', () => {
    stubFetch(() => new Promise<Response>(() => undefined) as unknown as Response);
    renderScreen();
    expect(screen.getByRole('status')).toHaveTextContent('Loading…');
  });

  it('shows the error and a Retry button on HTTP 503, and refetches on click', async () => {
    let calls = 0;
    const fetchFn = stubFetch(() => {
      calls += 1;
      return calls === 1 ? json({ detail: 'store unavailable' }, 503) : json(UAH);
    });
    renderScreen();
    expect(await screen.findByText('store unavailable')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('region', { name: 'Overview' })).toBeInTheDocument();
    expect(fetchFn).toHaveBeenCalledTimes(2);
  });

  it('renders the Months heading and requests /api/months with currency UAH when ?currency=UAH', async () => {
    const fetchFn = stubFetch(() => json(UAH));
    renderScreen('?currency=UAH');
    expect(await screen.findByRole('heading', { level: 1, name: 'Months' })).toBeInTheDocument();
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/months') && u.includes('currency=UAH'))).toBe(true);
  });

  it('sends currency=USD when ?currency=USD', async () => {
    const fetchFn = stubFetch(() => json(UAH));
    renderScreen('?currency=USD');
    await screen.findByRole('heading', { level: 1, name: 'Months' });
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/months') && u.includes('currency=USD'))).toBe(true);
  });
});

describe('MonthsScreen currency toggle', () => {
  it('renders the Currency toggle in the screen', async () => {
    renderScreen();
    expect(await screen.findByRole('group', { name: 'Currency' })).toBeInTheDocument();
  });
});

describe('MonthsScreen averages', () => {
  it('shows four stat cards labelled Income, Plan, Spent, Balance with the average values', async () => {
    stubFetch(() => json(UAH));
    renderScreen();
    const avg = await screen.findByRole('region', { name: 'Averages' });
    const a = UAH.averages;
    const pairs: [string, string][] = [
      ['Income', a.income],
      ['Plan', a.plan],
      ['Spent', a.spent],
      ['Balance', a.balance],
    ];
    for (const [label, value] of pairs) {
      const el = within(avg).getByText(leafText(label));
      const card = el.closest('.stat-card');
      expect(card, label + ' card is a .stat-card (MF-29/T5 D1)').not.toBeNull();
      expect(card?.textContent).toContain(money(value, 'UAH'));
    }
  });

  it('still renders four stat cards for cycles_counted 0 and zero strings', async () => {
    const zero: MonthsData = {
      ...UAH,
      averages: { income: '0.00', plan: '0.00', spent: '0.00', balance: '0.00', cycles_counted: 0 },
    };
    stubFetch(() => json(zero));
    renderScreen();
    const avg = await screen.findByRole('region', { name: 'Averages' });
    for (const label of ['Income', 'Plan', 'Spent', 'Balance']) {
      const el = within(avg).getByText(leafText(label));
      const card = el.closest('.stat-card');
      expect(card, label + ' card is a .stat-card (MF-29/T5 D1)').not.toBeNull();
      expect(card?.textContent).toContain(money('0.00', 'UAH'));
    }
  });
});

describe('MonthsScreen stat width hint', () => {
  it('sets --chars on .months-stats to the longest average value length', async () => {
    const wide: MonthsData = { ...UAH, averages: { ...UAH.averages, balance: '-1234567.89' } };
    stubFetch(() => json(wide));
    const { container } = renderScreen();
    await screen.findByRole('region', { name: 'Averages' });
    const grid = container.querySelector('.months-stats') as HTMLElement;
    expect(grid.style.getPropertyValue('--chars')).toBe('15');
  });
});

describe('MonthsScreen overview', () => {
  it('has one row per month in the given order, with Open / Closed chips and days left', async () => {
    stubFetch(() => json(UAH));
    renderScreen();
    const ov = await screen.findByRole('region', { name: 'Overview' });
    const bodyRows = within(ov)
      .getAllByRole('row')
      .filter((r) => within(r).queryAllByRole('columnheader').length === 0);
    expect(bodyRows).toHaveLength(UAH.overview.length);
    UAH.overview.forEach((m, i) => {
      const row = bodyRows[i] as HTMLElement;
      expect(row).toHaveTextContent(m.month);
      if (m.open) {
        expect(within(row).getByText('Open')).toBeInTheDocument();
        expect(row.textContent).toContain(String(m.days_left) + ' days left');
        expect(within(row).queryByText('Closed')).toBeNull();
      } else {
        expect(within(row).getByText('Closed')).toBeInTheDocument();
        expect(within(row).queryByText('Open')).toBeNull();
        expect(row.textContent).not.toMatch(/days? left/);
      }
    });
  });
});

describe('MonthsScreen history', () => {
  it('has a Spent / Plan / Count toggle, Spent pressed by default, one row per category, no Total row', async () => {
    stubFetch(() => json(UAH));
    renderScreen();
    const hist = await screen.findByRole('region', { name: 'History' });
    expect(within(hist).getByRole('button', { name: 'Spent' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(hist).getByRole('button', { name: 'Plan' })).toHaveAttribute('aria-pressed', 'false');
    expect(within(hist).getByRole('button', { name: 'Count' })).toHaveAttribute('aria-pressed', 'false');
    for (const r of UAH.history.rows) {
      expect(within(hist).getByText(leafText(r.category))).toBeInTheDocument();
    }
    expect(within(hist).queryByText(/^total$/i)).toBeNull();
    const food = UAH.history.rows[0];
    const foodRow = rowOf(hist, 'Food');
    expect(foodRow.textContent).toContain(money(food?.cells[0]?.spent as string, 'UAH'));
  });

  it('switches to Plan and Count values', async () => {
    stubFetch(() => json(UAH));
    renderScreen();
    const hist = await screen.findByRole('region', { name: 'History' });
    const cell = UAH.history.rows[0]?.cells[0] as MonthsData['history']['rows'][number]['cells'][number];
    await userEvent.click(within(hist).getByRole('button', { name: 'Plan' }));
    expect(within(hist).getByRole('button', { name: 'Plan' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(hist).getByRole('button', { name: 'Spent' })).toHaveAttribute('aria-pressed', 'false');
    expect(rowOf(hist, 'Food').textContent).toContain(money(cell.plan, 'UAH'));
    await userEvent.click(within(hist).getByRole('button', { name: 'Count' }));
    expect(within(hist).getByRole('button', { name: 'Count' })).toHaveAttribute('aria-pressed', 'true');
    const cells = within(rowOf(hist, 'Food')).getAllByRole('cell');
    expect(cells.map((c) => c.textContent)).toContain(String(cell.count));
  });

  it('shows — for a month missing from a row, and only there', async () => {
    stubFetch(() => json(UAH));
    renderScreen();
    const hist = await screen.findByRole('region', { name: 'History' });
    const rent = UAH.history.rows.find((r) => r.category === 'Rent');
    const missing = UAH.history.months.filter((m) => !rent?.cells.some((c) => c.month === m));
    expect(missing.length).toBeGreaterThanOrEqual(1); // positive control on the mock
    const rentCells = within(rowOf(hist, 'Rent')).getAllByRole('cell');
    const dashes = rentCells.filter((c) => c.textContent === '—');
    expect(dashes).toHaveLength(missing.length);
    const foodCells = within(rowOf(hist, 'Food')).getAllByRole('cell');
    expect(foodCells.filter((c) => c.textContent === '—')).toHaveLength(0);
  });
});

describe('MonthsScreen ≈ on plan figures', () => {
  it('prefixes ≈ on every plan figure in ALL: average, overview and history Plan mode', async () => {
    stubFetch(() => json(ALL));
    renderScreen('?currency=ALL');
    const avg = await screen.findByRole('region', { name: 'Averages' });
    expect(within(avg).getByText(leafText(approx(money(ALL.averages.plan, 'ALL'))))).toBeInTheDocument();
    expect(within(avg).getByText(leafText(money(ALL.averages.spent, 'ALL')))).toBeInTheDocument();
    const ov = screen.getByRole('region', { name: 'Overview' });
    expect(within(ov).getAllByText(leafText(approx(money(ALL.overview[0]?.plan as string, 'ALL')))).length).toBeGreaterThanOrEqual(1);
    expect(ov.textContent?.split('≈').length).toBe(ALL.overview.length + 1); // plan column only
    const hist = screen.getByRole('region', { name: 'History' });
    expect(hist.textContent).not.toContain('≈'); // Spent mode
    await userEvent.click(within(hist).getByRole('button', { name: 'Plan' }));
    const food = ALL.history.rows[0];
    for (const c of food?.cells ?? []) {
      expect(within(rowOf(hist, 'Food')).getAllByText(leafText(approx(money(c.plan, 'ALL')))).length).toBeGreaterThanOrEqual(1);
    }
  });

  it('shows no ≈ anywhere in UAH, including history Plan mode', async () => {
    stubFetch(() => json(UAH));
    renderScreen('?currency=UAH');
    const avg = await screen.findByRole('region', { name: 'Averages' });
    expect(within(avg).getByText(leafText(money(UAH.averages.plan, 'UAH')))).toBeInTheDocument(); // positive control
    const hist = screen.getByRole('region', { name: 'History' });
    await userEvent.click(within(hist).getByRole('button', { name: 'Plan' }));
    expect(document.body.textContent).not.toContain('≈');
  });
});

describe('MonthsScreen is read-only', () => {
  it('has no write controls', async () => {
    stubFetch(() => json(UAH));
    const { container } = renderScreen();
    expect(await screen.findByRole('region', { name: 'Overview' })).toBeInTheDocument();
    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input[type="text"], input:not([type]), textarea')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(screen.queryAllByRole('button', { name: /save|delete|edit|add|new|change/i })).toHaveLength(0);
  });
});

describe('MonthsScreen default currency', () => {
  it('requests /api/months with currency=ALL when the URL has no ?currency=', async () => {
    const fetchFn = stubFetch(() => json(UAH));
    renderScreen();
    await screen.findByRole('heading', { level: 1, name: 'Months' });
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/months') && u.includes('currency=ALL'))).toBe(true);
  });
});

// --- MF-15/T3: Variant B colours ---
const CAT_COLOURS = { Food: fixture.presets[2] as string };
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
const META_C = {
  months: ['2099-01'],
  open_month: '2099-01',
  categories: ['Food', 'Kids'],
  to_review_count: 0,
  today: '2099-01-10',
  category_colours: CAT_COLOURS,
};
const metaClient = () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(['meta'], META_C);
  return client;
};

const routedFetch = (data: unknown) => {
  vi.stubGlobal('fetch', (input: RequestInfo | URL) =>
    Promise.resolve(
      new Response(JSON.stringify(String(input).startsWith('/api/meta') ? META_C : data), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    ),
  );
};
const renderColoured = (ui: ReactElement, path: string) =>
  render(
    <QueryClientProvider client={metaClient()}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );

describe('MonthsScreen history category dots (MF-15/T3)', () => {
  it('puts a cat-dot in the category cell: Food in its colour, Kids in the fallback', async () => {
    routedFetch(UAH);
    renderColoured(<MonthsScreen />, '/months?currency=UAH');
    const hist = await screen.findByRole('region', { name: 'History' });
    const firstCell = (name: string) =>
      within(hist)
        .getAllByRole('row')
        .map((r) => r.querySelector('td'))
        .find((td) => td?.textContent?.trim() === name);
    await waitFor(() => expect(pairOf(firstCell('Food')?.querySelector('.cat-dot'))).toEqual([FOOD, FD.dBase]));
    expect(allVars(firstCell('Food')?.querySelector('.cat-dot'))).toEqual(EXPECT_FOOD);
    expect(pairOf(firstCell('Kids')?.querySelector('.cat-dot'))).toEqual([NONE, NONE]);
    expect(allVars(firstCell('Kids')?.querySelector('.cat-dot'))).toEqual(EXPECT_NONE);
    expect(firstCell('Food')?.querySelector('.cat-dot')?.getAttribute('aria-hidden')).toBe('true');
  });
});

describe('MonthsScreen cycle that has not started', () => {
  it('shows "Not started", not "Closed", for a month later than the open one', async () => {
    const [first, second, third, ...rest] = UAH.overview;
    const data = {
      ...UAH,
      overview: [{ ...first!, open: false, days_left: null }, { ...second!, open: true, days_left: 3 }, third!, ...rest],
    };
    stubFetch(() => json(data));
    renderScreen();
    const overview = await screen.findByRole('region', { name: 'Overview' });
    const future = rowOf(overview, first!.month);
    expect(within(future).queryByText('Closed')).toBeNull();
    expect(within(future).getByText('Not started')).toBeInTheDocument();
    expect(within(rowOf(overview, second!.month)).getByText('Open')).toBeInTheDocument();
    expect(within(rowOf(overview, third!.month)).getByText('Closed')).toBeInTheDocument();
  });
});

describe('an old ?currency=USD with base EUR (MF-50/T5 A5)', () => {
  afterEach(() => {
    setBaseCurrency('UAH');
    localStorage.clear();
  });

  it('asks for /api/months in the ALL view', async () => {
    setBaseCurrency('EUR');
    const fn = vi.fn<typeof fetch>(() => new Promise<Response>(() => undefined));
    vi.stubGlobal('fetch', fn);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/months?currency=USD']}>
          <MonthsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).startsWith('/api/months'))).toBe(true));
    const urls = fn.mock.calls.map((c) => String(c[0])).filter((u) => u.startsWith('/api/months'));
    expect(urls.filter((u) => u.includes('currency=USD'))).toEqual([]);
  });
});
