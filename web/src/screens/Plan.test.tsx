import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import type { ReactElement } from 'react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../palette.fixture.json';
import { listOptions, pickOption } from '../test/select';
import type { PlanScreen as PlanData } from '../api';
import { approx, money, signed, setBaseCurrency } from '../format';
import { AddPlanLine, PlanScreen } from './Plan';
import { allStale } from '../test/allStale';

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
  income: [],
  income_total: [],
  left: [],
  open_month: null,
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
    stubFetch(() => json({ months: [], categories: [], total: [], income: [], income_total: [], left: [] }));
    renderScreen();
    expect(await screen.findByText('A month comes first')).toBeInTheDocument();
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
    const left = DATA.months.map((m) => cell(m, '10.00'));
    stubFetch(() => json({ ...DATA, left }));
    renderScreen('?currency=UAH');
    const g = await grid();
    const headers = within(g).getAllByRole('columnheader').map((h) => h.textContent);
    expect(headers).toEqual(['Category', ...DATA.months.map((m) => m + signed('10.00', 'UAH') + 'left after plan')]);
  });

  it('has one row per category with its cells formatted as money', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    const rows = bodyRows(g).filter((r) => !r.classList.contains('plan-section') && !r.textContent?.includes('Total planned'));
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
    const total = rowWith(g, 'Total planned');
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
      income: [],
      income_total: [cell('2099-01', '0.00')],
      left: [],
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
    expect(rowWith(g, 'Total planned').textContent).toContain(approx(money('7777.00', 'ALL')));
    expect(rowWith(g, 'Food').textContent).toContain(approx(money('1000.00', 'ALL')));
    await userEvent.click(within(g).getByRole('button', { name: /Food/ }));
    const markets = within(g).getByText('Markets').closest('tr') as HTMLElement;
    expect(markets.textContent).toContain(approx(money('250.25', 'ALL')));
  });

  it('shows no ≈ in UAH, Total and expanded subcategories included', async () => {
    stubFetch(() => json(DATA));
    renderScreen('?currency=UAH');
    const g = await grid();
    expect(rowWith(g, 'Total planned').textContent).toContain(money('7777.00', 'UAH')); // positive control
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

describe('PlanScreen category colours (MF-15/T3)', () => {
  const PLAN_C: PlanData = {
    ...DATA,
    categories: [...DATA.categories, { category: 'Kids', cells: [cell('2099-01', '5.00')], subcategories: [] }],
  };

  it('category row first cell carries cat-stripe: Food in its colour, Kids in the fallback', async () => {
    routedFetch(PLAN_C);
    renderColoured(<PlanScreen />, '/plan');
    const g = await grid();
    const first = (name: string) => rowWith(g, name)?.querySelector('td');
    await waitFor(() => expect(pairOf(first('Food'))).toEqual([FOOD, FD.dBase]));
    expect(allVars(first('Food'))).toEqual(EXPECT_FOOD);
    expect(first('Food')?.classList.contains('cat-stripe')).toBe(true);
    expect(pairOf(first('Kids'))).toEqual([NONE, NONE]);
    expect(allVars(first('Kids'))).toEqual(EXPECT_NONE);
    expect(first('Kids')?.classList.contains('cat-stripe')).toBe(true);
  });

  it('subcategory row has a cat-dot in the parent category colour', async () => {
    routedFetch(PLAN_C);
    renderColoured(<PlanScreen />, '/plan');
    const g = await grid();
    await userEvent.click(within(rowWith(g, 'Food')).getByRole('button'));
    const sub = rowWith(g, 'Groceries');
    await waitFor(() => expect(pairOf(sub?.querySelector('td .cat-dot'))).toEqual([FOOD, FD.dBase]));
    expect(allVars(sub?.querySelector('td .cat-dot'))).toEqual(EXPECT_FOOD);
  });
});

describe('PlanScreen rate note (MF-20)', () => {
  it('shows the NBU rate note when the data carries a rate', async () => {
    stubFetch(() => json({ ...DATA, rate: { day: '2098-12-28', rate: '41.50' } }));
    renderScreen('?currency=ALL');
    await grid();
    expect(screen.getByText(/USD lines are converted at the NBU rate of 2098-12-28: 41\.50 UAH\./)).toBeInTheDocument();
  });

  it('shows no rate note when the data has no rate', async () => {
    stubFetch(() => json(DATA));
    renderScreen('?currency=ALL');
    await grid();
    expect(screen.queryByText(/converted at the NBU rate/)).toBeNull();
  });
});

// --- MF-19/T2: edit one plan cell ---
const lc = (month: string, amount: string, currency: string | null, native: string | null) => ({ month, amount, currency, native });

// open_month 2099-02: 2099-01 is closed. Markets is a USD line (native differs from the UAH-view amount).
// Other has no line in 2099-03 (currency null). The null-name sub has a UAH line in 2099-03.
const EDIT: PlanData = {
  income: [],
  income_total: [],
  left: [],
  months: ['2099-01', '2099-02', '2099-03'],
  open_month: '2099-02',
  categories: [
    {
      category: 'Food',
      cells: [cell('2099-01', '1000.00'), cell('2099-02', '1100.50'), cell('2099-03', '1200.00')],
      subcategories: [
        { subcategory: 'Groceries', cells: [lc('2099-01', '800.00', 'UAH', '800.00'), lc('2099-02', '850.25', 'UAH', '850.25'), lc('2099-03', '900.00', 'UAH', '900.00')] },
        { subcategory: 'Markets', cells: [lc('2099-01', '200.00', 'USD', '5.00'), lc('2099-02', '250.25', 'USD', '6.00'), lc('2099-03', '300.00', 'USD', '7.00')] },
        { subcategory: 'Other', cells: [lc('2099-02', '0.00', null, null), lc('2099-03', '0.00', null, null)] },
        { subcategory: null, cells: [lc('2099-03', '50.00', 'UAH', '50.00')] },
      ],
    },
  ],
  total: [cell('2099-01', '1000.00'), cell('2099-02', '1100.50'), cell('2099-03', '1200.00')],
};


type Put = { month: string; category: string; subcategory: string; currency: string; amount: string };

function renderEdit(opts: { data?: PlanData; put?: () => Response } = {}) {
  const puts: { init: RequestInit; body: Put }[] = [];
  const fetchFn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'PUT' && url.startsWith('/api/plan')) {
      puts.push({ init, body: JSON.parse(String(init.body)) as Put });
      return Promise.resolve((opts.put ?? (() => json({ month: '2099-02', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '1.00' })))());
    }
    return Promise.resolve(url.startsWith('/api/plan') ? json(opts.data ?? EDIT) : json({}, 404));
  });
  vi.stubGlobal('fetch', fetchFn);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/plan?currency=UAH']}>
        <PlanScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { puts, invalidate };
}

// The td of a sub row for a month (column 0 is the name).
const subCell = (g: HTMLElement, sub: string, month: string) => {
  const row = (sub === 'No subcategory' ? within(g).getByText(sub) : within(g).getByText(sub)).closest('tr') as HTMLElement;
  return row.querySelectorAll('td')[1 + EDIT.months.indexOf(month)] as HTMLElement;
};
const expandFood = async (g: HTMLElement) => userEvent.click(within(g).getByRole('button', { name: /Food/ }));
const openEditor = async (g: HTMLElement, sub: string, month: string) => {
  await userEvent.click(within(subCell(g, sub, month)).getByRole('button'));
  return screen.findByRole('dialog'); // T8/O1: the editor is a popover in document.body, not in the cell
};

describe('PlanScreen editable cells (MF-19/T2)', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  it('shows an amount button only for months >= open_month with a currency', async () => {
    renderEdit();
    const g = await grid();
    await expandFood(g);
    expect(within(subCell(g, 'Groceries', '2099-01')).queryByRole('button')).toBeNull();
    expect(within(subCell(g, 'Groceries', '2099-02')).getByRole('button')).toHaveTextContent(money('850.25', 'UAH'));
    expect(within(subCell(g, 'Groceries', '2099-03')).getByRole('button')).toHaveTextContent(money('900.00', 'UAH'));
    expect(within(subCell(g, 'Markets', '2099-01')).queryByRole('button')).toBeNull();
    expect(within(subCell(g, 'Markets', '2099-02')).getByRole('button')).toBeInTheDocument();
  });

  it('shows no button on a sub cell whose currency is null, even in an open month', async () => {
    renderEdit();
    const g = await grid();
    await expandFood(g);
    expect(within(subCell(g, 'Other', '2099-02')).queryByRole('button')).toBeNull();
    expect(within(subCell(g, 'Other', '2099-03')).queryByRole('button')).toBeNull();
  });

  it('shows no button on any sub cell when open_month is null', async () => {
    renderEdit({ data: { ...EDIT, open_month: null } });
    const g = await grid();
    await expandFood(g);
    for (const sub of ['Groceries', 'Markets']) {
      for (const m of EDIT.months) expect(within(subCell(g, sub, m)).queryByRole('button')).toBeNull();
    }
  });

  it('never shows an editor button on a category row (toggle only) or on the Total row', async () => {
    renderEdit();
    const g = await grid();
    await expandFood(g);
    const food = rowWith(g, 'Food');
    expect(within(food).getAllByRole('button')).toHaveLength(1); // the toggle
    expect(within(food).getAllByRole('button')[0]).toHaveAttribute('aria-expanded');
    expect(within(rowWith(g, 'Total planned')).queryAllByRole('button')).toHaveLength(0);
  });

  it('click opens an inline editor prefilled with native (not the converted amount), with the currency label, Save and Cancel', async () => {
    renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Markets', '2099-02');
    expect(within(td).getByRole('textbox')).toHaveValue('6.00');
    expect(within(td).getByRole('textbox')).toHaveAttribute('inputmode', 'decimal');
    expect(within(td).getByText('USD')).toBeInTheDocument();
    expect(within(td).getByRole('button', { name: 'Save' })).toBeInTheDocument();
    expect(within(td).getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
  });

  it('Cancel and Escape close the editor and send nothing', async () => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    let td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.click(within(td).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('textbox')).toBeNull();
    td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.type(within(td).getByRole('textbox'), '9{Escape}');
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(puts).toHaveLength(0);
  });

  it('Enter in the input saves: PUT /api/plan with the line and no authorization header', async () => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Markets', '2099-02');
    const input = within(td).getByRole('textbox');
    await userEvent.clear(input);
    await userEvent.type(input, '12.5{Enter}');
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].init.headers).not.toHaveProperty('authorization');
    expect(puts[0].body).toEqual({ month: '2099-02', category: 'Food', subcategory: 'Markets', currency: 'USD', amount: '12.5' });
  });

  it('trims the input and turns a comma into a dot before sending', async () => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-03');
    const input = within(td).getByRole('textbox');
    await userEvent.clear(input);
    await userEvent.type(input, '  1234,5 ');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.amount).toBe('1234.5');
  });

  it.each([
    ['a normal space', ' '],
    ['U+00A0', String.fromCodePoint(0xa0)],
    ['U+202F', String.fromCodePoint(0x202f)],
  ])('drops %s inside the number before sending', async (_name, space) => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-03');
    const input = within(td).getByRole('textbox');
    await userEvent.clear(input);
    await userEvent.type(input, '1' + space + '234,5');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.amount).toBe('1234.5');
  });

  it('sends subcategory "" for a null subcategory', async () => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'No subcategory', '2099-03');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.subcategory).toBe('');
  });

  it('on success invalidates plan, cycle and months and closes the editor', async () => {
    const { puts, invalidate } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole('textbox')).toBeNull());
    await waitFor(() => expect(allStale(invalidate)).toBe(true));
  });

  it('on 400 shows the detail as an alert under the cell and keeps the editor open', async () => {
    const { puts, invalidate } = renderEdit({ put: () => json({ detail: 'amount must be a positive number' }, 400) });
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(await screen.findByRole('alert')).toHaveTextContent('amount must be a positive number');
    expect(screen.getByRole('textbox')).toBeInTheDocument();
    expect(invalidate).not.toHaveBeenCalled();
  });

  it('the amount button names its subcategory and month', async () => {
    renderEdit();
    const g = await grid();
    await expandFood(g);
    expect(within(g).queryByRole('button', { name: /^Edit Groceries, 2099-02/ })).not.toBeNull();
    expect(within(g).queryByRole('button', { name: /^Edit Markets, 2099-03/ })).not.toBeNull();
    expect(within(g).queryByRole('button', { name: /^Edit No subcategory, 2099-03/ })).not.toBeNull();
  });

  it('focus returns to the amount button after Cancel and after Escape', async () => {
    renderEdit();
    const g = await grid();
    await expandFood(g);
    let td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.click(within(td).getByRole('button', { name: 'Cancel' }));
    expect(document.activeElement).toBe(within(subCell(g, 'Groceries', '2099-02')).getByRole('button'));
    td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.type(within(td).getByRole('textbox'), '{Escape}');
    expect(document.activeElement).toBe(within(subCell(g, 'Groceries', '2099-02')).getByRole('button'));
  });

  it('Escape on the Save button closes the editor', async () => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    within(td).getByRole('button', { name: 'Save' }).focus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(puts).toHaveLength(0);
  });

  it('the editor closes on success without waiting for the refetch', async () => {
    const { puts, invalidate } = renderEdit();
    const g = await grid();
    await expandFood(g);
    invalidate.mockImplementation(() => new Promise<void>(() => undefined));
    const td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole('textbox')).toBeNull());
  });
});

describe('MF-19/T3 editor token field and layout', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  const open = async (opts: Parameters<typeof renderEdit>[0] = {}) => {
    const r = renderEdit(opts);
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    return { ...r, g, td };
  };

  it('MF-47: there is no element labelled "Write token" and Save is enabled at once', async () => {
    const { td } = await open();
    expect(screen.queryByLabelText('Write token')).toBeNull();
    expect(within(td).getByRole('button', { name: 'Save' })).toBeEnabled();
  });

  it('6: amount input, currency label, Save and Cancel share one .plan-editor-row', async () => {
    const { td } = await open();
    const amount = within(td).getByRole('textbox');
    const row = amount.closest('.plan-editor-row') as HTMLElement;
    expect(row).not.toBeNull();
    expect(within(row).getByText('UAH')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Save' }).closest('.plan-editor-row')).toBe(row);
    expect(within(row).getByRole('button', { name: 'Cancel' }).closest('.plan-editor-row')).toBe(row);
  });

  it('6b: the error note is its own row, outside the amount row', async () => {
    const { td, puts } = await open({ put: () => json({ detail: 'bad amount' }, 400) });
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    const alert = await screen.findByRole('alert');
    const amountRow = within(td).getByRole('textbox').closest('.plan-editor-row') as HTMLElement;
    expect(amountRow).not.toBeNull();
    expect(amountRow).not.toContainElement(alert);
  });

  it('7: Save and Cancel carry btn; Save also btn-primary', async () => {
    const { td } = await open();
    const save = within(td).getByRole('button', { name: 'Save' });
    expect(save.className).toBe('btn btn-primary');
    expect(within(td).getByRole('button', { name: 'Cancel' }).className).toBe('btn btn-ghost');
  });
});

describe('MF-19/T3 Juice port markup', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  const open = async (opts: Parameters<typeof renderEdit>[0] = {}) => {
    const r = renderEdit(opts);
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    return { ...r, g, td };
  };

  it('a: the amount input and the currency label share one .plan-editor-amount inside .plan-editor', async () => {
    const { td } = await open();
    const box = td.querySelector('.plan-editor-amount') as HTMLElement;
    expect(box).not.toBeNull();
    expect(td.querySelector('.plan-editor')).toContainElement(box);
    expect(box).toContainElement(within(td).getByRole('textbox'));
    expect(box).toContainElement(within(td).getByText('UAH'));
  });

  it('b: .plan-editor-amount has has-error only while the error note is shown', async () => {
    const { td, puts } = await open({ put: () => json({ detail: 'bad amount' }, 400) });
    const box = td.querySelector('.plan-editor-amount') as HTMLElement;
    expect(box).not.toBeNull();
    expect(box).not.toHaveClass('has-error');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    await screen.findByRole('alert');
    expect(td.querySelector('.plan-editor-amount')).toHaveClass('has-error');
  });

});


// --- MF-22/T2: add a plan line ---
type AddPut = { init: RequestInit; body: Put };
const ADD_CATS = {
  categories: [
    { category: 'Food', subcategories: ['Groceries', 'Markets', 'Snacks'] },
    { category: 'Pets', subcategories: [] },
    { category: 'Travel', subcategories: ['Flights'] },
  ],
};

// Fetch-level stub: GET /api/categories, GET /api/plan (state moves after a successful PUT), PUT /api/plan.
function renderAdd(
  opts: { data?: PlanData; put?: (n: number, body: Put) => Response; afterPut?: PlanData } = {},
) {
  const puts: AddPut[] = [];
  let current: PlanData = opts.data ?? EDIT;
  const fetchFn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'PUT' && url.startsWith('/api/plan')) {
      const body = JSON.parse(String(init.body)) as Put;
      puts.push({ init, body });
      const res = opts.put ? opts.put(puts.length, body) : json(body);
      if (res.ok && opts.afterPut) current = opts.afterPut;
      return Promise.resolve(res);
    }
    if (url.startsWith('/api/categories')) return Promise.resolve(json(ADD_CATS));
    return Promise.resolve(url.startsWith('/api/plan') ? json(current) : json({}, 404));
  });
  vi.stubGlobal('fetch', fetchFn);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/plan?currency=UAH']}>
        <PlanScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { puts, fetchFn };
}

async function openAdd() {
  const g = await grid();
  await userEvent.click(within(g).getByRole('button', { name: 'Add a plan line' }));
  return g;
}
const optionNames = (select: HTMLElement) => listOptions(userEvent, select);
const pickCategory = async (g: HTMLElement, name: string) =>
  pickOption(userEvent, within(g).getByLabelText('Category'), name);

describe('PlanScreen add a plan line (MF-22/T2)', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  it('lists the categories and, once one is chosen, its subcategories after "No subcategory"', async () => {
    renderAdd();
    const g = await openAdd();
    expect(await optionNames(within(g).getByLabelText('Category'))).toEqual(['Choose a category', 'Food', 'Pets', 'Travel']);
    await pickCategory(g, 'Food');
    expect(await optionNames(within(g).getByLabelText('Subcategory'))).toEqual(['No subcategory', 'Groceries', 'Markets', 'Snacks']);
  });

  it('a category with no subcategories offers only "No subcategory"', async () => {
    renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Pets');
    expect(await optionNames(within(g).getByLabelText('Subcategory'))).toEqual(['No subcategory']);
  });

  it('offers 12 months from the open one, the open month selected', async () => {
    renderAdd();
    const g = await openAdd();
    const month = within(g).getByLabelText('Month');
    expect(await optionNames(month)).toEqual(monthsFrom(2099, 2));
    expect(month).toHaveTextContent(/^\s*2099-02\s*$/);
  });

  it('Save is disabled until a category is chosen', async () => {
    renderAdd();
    const g = await openAdd();
    const save = within(g).getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled();
    await pickCategory(g, 'Food');
    expect(save).toBeEnabled();
  });

  it('Only this month sends one PUT with the exact body', async () => {
    const { puts } = renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await pickOption(userEvent, within(g).getByLabelText('Subcategory'), 'Groceries');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body).toEqual({ month: '2099-02', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '500' });
  });

  it.each([
    ['a normal space', ' '],
    ['U+00A0', String.fromCodePoint(0xa0)],
    ['U+202F', String.fromCodePoint(0x202f)],
  ])('sends an amount typed with %s inside as a plain number', async (_name, space) => {
    const { puts } = renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await userEvent.type(within(g).getByLabelText('Amount'), '1' + space + '234,5');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.amount).toBe('1234.5');
  });

  it('"No subcategory" sends subcategory as an empty string', async () => {
    const { puts } = renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Pets');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body).toEqual({ month: '2099-02', category: 'Pets', subcategory: '', currency: 'UAH', amount: '500' });
  });

  it('Every month from this one sends one PUT per month from the chosen one to the last shown month, in order', async () => {
    const { puts } = renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await pickOption(userEvent, within(g).getByLabelText('Subcategory'), 'Groceries');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Every month from this one' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts.map((p) => p.body)).toEqual([
      { month: '2099-02', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '500' },
      { month: '2099-03', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '500' },
    ]);
  });

  it('Every month from this one on the last month sends one PUT', async () => {
    const { puts } = renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await pickOption(userEvent, within(g).getByLabelText('Month'), '2099-03');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Every month from this one' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.month).toBe('2099-03');
  });

  it('after Save the new subcategory row is in the refetched grid', async () => {
    const afterPut: PlanData = {
      ...EDIT,
      categories: [
        {
          ...EDIT.categories[0],
          subcategories: [...EDIT.categories[0].subcategories, { subcategory: 'Snacks', cells: [lc('2099-02', '500.00', 'UAH', '500.00')] }],
        },
      ],
    };
    const { puts } = renderAdd({ afterPut });
    const g = await openAdd();
    await expandFood(g);
    expect(within(g).queryByText('Snacks')).toBeNull();
    await pickCategory(g, 'Food');
    await pickOption(userEvent, within(g).getByLabelText('Subcategory'), 'Snacks');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(await within(await grid()).findByText('Snacks')).toBeInTheDocument();
  });

  it('a new category row appears with its subcategory', async () => {
    const afterPut: PlanData = {
      ...EDIT,
      categories: [
        ...EDIT.categories,
        { category: 'Travel', cells: [cell('2099-02', '500.00')], subcategories: [{ subcategory: 'Flights', cells: [lc('2099-02', '500.00', 'UAH', '500.00')] }] },
      ],
    };
    const { puts } = renderAdd({ afterPut });
    const g = await openAdd();
    expect(within(g).queryByRole('button', { name: /Travel/ })).toBeNull();
    await pickCategory(g, 'Travel');
    await pickOption(userEvent, within(g).getByLabelText('Subcategory'), 'Flights');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    const toggle = await within(await grid()).findByRole('button', { name: /Travel/ });
    await userEvent.click(toggle);
    expect(await within(await grid()).findByText('Flights')).toBeInTheDocument();
  });

  it('a 400 shows its detail in one alert and keeps the input', async () => {
    const { puts } = renderAdd({ put: () => json({ detail: "subcategory is not in the category's list" }, 400) });
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    const alerts = await screen.findAllByRole('alert');
    expect(alerts).toHaveLength(1);
    expect(alerts[0]).toHaveTextContent("subcategory is not in the category's list");
    expect(within(g).getByLabelText('Amount')).toHaveValue('500');
    expect(within(g).getByLabelText('Category')).toHaveTextContent(/^\s*Food\s*$/);
  });

  it('Every month from this one stops at the first failed PUT and shows its detail', async () => {
    const { puts } = renderAdd({ put: () => json({ detail: 'month is closed' }, 400) });
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Every month from this one' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('month is closed');
    expect(puts).toHaveLength(1);
  });

  it('no open month, no control', async () => {
    renderAdd({ data: { ...EDIT, open_month: null } });
    const g = await grid();
    expect(within(g).queryByRole('button', { name: 'Add a plan line' })).toBeNull();
  });
});

describe('PlanScreen add a plan line fixes (MF-22/T2 fix round)', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('focus: Category after opening, the open button after Cancel and after a successful Save', async () => {
    renderAdd();
    const g = await openAdd();
    expect(within(g).getByLabelText('Category')).toHaveFocus();
    await userEvent.click(within(g).getByRole('button', { name: 'Cancel' }));
    expect(within(g).getByRole('button', { name: 'Add a plan line' })).toHaveFocus();
    await userEvent.click(within(g).getByRole('button', { name: 'Add a plan line' }));
    await pickCategory(g, 'Food');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(within(g).getByRole('button', { name: 'Add a plan line' })).toHaveFocus());
  });

  it('Every month from this one: PUT 1 ok, PUT 2 fails -> alert shows the detail and plan is refetched', async () => {
    const invalidate = vi.spyOn(QueryClient.prototype, 'invalidateQueries');
    const { puts } = renderAdd({ put: (n, body) => (n === 1 ? json(body) : json({ detail: 'month is closed' }, 400)) });
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Every month from this one' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('month is closed');
    expect(puts).toHaveLength(2);
    await waitFor(() => expect(allStale(invalidate)).toBe(true));
    expect(within(g).getByLabelText('Amount')).toHaveValue('500');
  });

  it('picking "No subcategory" again after a subcategory sends subcategory as an empty string', async () => {
    const { puts } = renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await pickOption(userEvent, within(g).getByLabelText('Subcategory'), 'Groceries');
    await pickOption(userEvent, within(g).getByLabelText('Subcategory'), 'No subcategory');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.subcategory).toBe('');
  });

  it('a successful Only this month Save invalidates plan, cycle and months', async () => {
    const invalidate = vi.spyOn(QueryClient.prototype, 'invalidateQueries');
    const { puts } = renderAdd();
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    await waitFor(() => expect(allStale(invalidate)).toBe(true));
  });
});

// MF-26/T1 fixture. open_month 2099-02. Cafe: UAH 100.00 in 01, 02, 04, 05; no line in 03 (currency UAH, native null).
// Fuel: UAH line in 02, no cell in 03, USD line in 04, two lines (currency null) in 05.
const FORWARD: PlanData = {
  income: [],
  income_total: [],
  left: [],
  months: ['2099-01', '2099-02', '2099-03', '2099-04', '2099-05'],
  open_month: '2099-02',
  categories: [
    {
      category: 'Food',
      cells: ['2099-01', '2099-02', '2099-03', '2099-04', '2099-05'].map((m) => cell(m, '200.00')),
      subcategories: [
        {
          subcategory: 'Cafe',
          cells: [
            lc('2099-01', '100.00', 'UAH', '100.00'),
            lc('2099-02', '100.00', 'UAH', '100.00'),
            lc('2099-03', '0.00', 'UAH', null),
            lc('2099-04', '100.00', 'UAH', '100.00'),
            lc('2099-05', '100.00', 'UAH', '100.00'),
          ],
        },
        {
          subcategory: 'Fuel',
          cells: [lc('2099-02', '100.00', 'UAH', '100.00'), lc('2099-04', '100.00', 'USD', '2.50'), lc('2099-05', '60.00', null, null)],
        },
      ],
    },
  ],
  total: ['2099-01', '2099-02', '2099-03', '2099-04', '2099-05'].map((m) => cell(m, '200.00')),
};

const fwdCell = (g: HTMLElement, sub: string, month: string) => {
  const row = within(g).getByText(sub).closest('tr') as HTMLElement;
  return row.querySelectorAll('td')[1 + FORWARD.months.indexOf(month)] as HTMLElement;
};
const openFwd = async (sub: string, month: string, opts: Parameters<typeof renderEdit>[0] = {}) => {
  const r = renderEdit({ data: FORWARD, ...opts });
  const g = await grid();
  await expandFood(g);
  await userEvent.click(within(fwdCell(g, sub, month)).getByRole('button'));
  await screen.findByRole('dialog'); // T8/O1: the editor is a popover in document.body
  return { ...r, g, td: () => screen.getByRole('dialog') };
};
const setAmount = async (td: HTMLElement, v: string) => {
  const input = within(td).getByRole('textbox');
  await userEvent.clear(input);
  await userEvent.type(input, v);
};
const chooseEvery = (td: HTMLElement) => userEvent.click(within(td).getByRole('radio', { name: 'From this month on' }));
const save = (td: HTMLElement) => userEvent.click(within(td).getByRole('button', { name: 'Save' }));

describe('MF-26 every month from this one', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  it('shows the "Apply to months" radiogroup with "This month" checked by default', async () => {
    const { td } = await openFwd('Cafe', '2099-02');
    const group = within(td()).getByRole('radiogroup', { name: 'Apply to months' });
    expect(within(group).getByRole('radio', { name: 'This month' })).toHaveAttribute('aria-checked', 'true');
    expect(within(group).getByRole('radio', { name: 'From this month on' })).toHaveAttribute('aria-checked', 'false');
  });

  it('"Only this month" + Save sends one PUT with today\'s body', async () => {
    const { puts, td } = await openFwd('Cafe', '2099-02');
    await setAmount(td(), '250');
    await userEvent.click(within(td()).getByRole('radio', { name: 'This month' }));
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body).toEqual({ month: '2099-02', category: 'Food', subcategory: 'Cafe', currency: 'UAH', amount: '250' });
  });

  it('"Every month from this one" sends one PUT per month from it to the last, in order, none for an earlier month', async () => {
    const { puts, td } = await openFwd('Cafe', '2099-02');
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(4));
    expect(puts.map((p) => p.body.month)).toEqual(['2099-02', '2099-03', '2099-04', '2099-05']);
    for (const p of puts) expect(p.body).toMatchObject({ category: 'Food', subcategory: 'Cafe', currency: 'UAH', amount: '250' });
  });

  it('a later month with no line gets a PUT', async () => {
    const { puts, td } = await openFwd('Cafe', '2099-02');
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts.length).toBeGreaterThan(0));
    await waitFor(() => expect(puts.map((p) => p.body.month)).toContain('2099-03'));
  });

  it('a later month with no line gets the edited cell\'s currency, not the server\'s UAH default', async () => {
    const data = structuredClone(FORWARD);
    data.categories[0].subcategories[1].cells = [lc('2099-02', '100.00', 'USD', '2.50'), lc('2099-03', '0.00', 'UAH', null)];
    const { puts, td } = await openFwd('Fuel', '2099-02', { data });
    await setAmount(td(), '3');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(4));
    expect(puts.map((p) => [p.body.month, p.body.currency])).toEqual([
      ['2099-02', 'USD'],
      ['2099-03', 'USD'],
      ['2099-04', 'USD'],
      ['2099-05', 'USD'],
    ]);
  });

  it('on the last month "Every month from this one" sends one PUT', async () => {
    const { puts, td } = await openFwd('Cafe', '2099-05');
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.month).toBe('2099-05');
  });

  it('a later month in another currency gets no PUT and is named only while "Every month" is selected', async () => {
    const { puts, td } = await openFwd('Fuel', '2099-02');
    expect(within(td()).queryByText(/Not changed: /)).toBeNull();
    await chooseEvery(td());
    expect(within(td()).getByText(/Not changed: /)).toHaveTextContent('2099-04 (plan in USD)');
    await userEvent.click(within(td()).getByRole('radio', { name: 'This month' }));
    expect(within(td()).queryByText(/Not changed: /)).toBeNull();
    await chooseEvery(td());
    await setAmount(td(), '250');
    await save(td());
    await waitFor(() => expect(puts.length).toBeGreaterThan(0));
    await waitFor(() => expect(puts.map((p) => p.body.month)).toEqual(['2099-02', '2099-03']));
  });

  it('a later month with two lines gets no PUT and is named "(plan in two lines)"', async () => {
    const { puts, td } = await openFwd('Fuel', '2099-02');
    await chooseEvery(td());
    expect(within(td()).getByText(/Not changed: /)).toHaveTextContent('2099-05 (plan in two lines)');
    await setAmount(td(), '250');
    await save(td());
    await waitFor(() => expect(puts.length).toBeGreaterThan(0));
    await waitFor(() => expect(puts.map((p) => p.body.month)).not.toContain('2099-05'));
    expect(puts.map((p) => p.body.month)).not.toContain('2099-05');
  });

  it('PUT 1 ok, PUT 2 fails with 400: alert, editor stays open, refetch, no PUT after', async () => {
    let n = 0;
    const { puts, invalidate, td } = await openFwd('Cafe', '2099-02', {
      put: () => (++n === 2 ? json({ detail: 'month is closed' }, 400) : json({ month: '2099-02', category: 'Food', subcategory: 'Cafe', currency: 'UAH', amount: '1.00' })),
    });
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(await within(td()).findByRole('alert')).toHaveTextContent('month is closed');
    expect(within(td()).getByRole('textbox')).toHaveValue('250');
    await waitFor(() => expect(allStale(invalidate)).toBe(true));
    expect(puts).toHaveLength(2);
  });

  it('on success the editor closes and invalidateQueries runs once, with no filter', async () => {
    const { puts, invalidate, g, td } = await openFwd('Cafe', '2099-02');
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(4));
    await waitFor(() => expect(within(fwdCell(g, 'Cafe', '2099-02')).queryByRole('textbox')).toBeNull());
    expect(invalidate).toHaveBeenCalledTimes(1);
    expect(allStale(invalidate)).toBe(true);
  });

  it('reopening the editor after an "every" save shows "Only this month" selected', async () => {
    const { puts, g, td } = await openFwd('Cafe', '2099-02');
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(4));
    await waitFor(() => expect(screen.queryByRole('textbox')).toBeNull());
    await userEvent.click(within(fwdCell(g, 'Cafe', '2099-02')).getByRole('button'));
    const group = within(await screen.findByRole('dialog')).getByRole('radiogroup', { name: 'Apply to months' });
    expect(within(group).getByRole('radio', { name: 'This month' })).toHaveAttribute('aria-checked', 'true');
  });

  it('Enter in the amount input saves with the selected choice', async () => {
    const { puts, td } = await openFwd('Cafe', '2099-04');
    await chooseEvery(td());
    const input = within(td()).getByRole('textbox');
    await userEvent.clear(input);
    await userEvent.type(input, '77{Enter}');
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts.map((p) => p.body.month)).toEqual(['2099-04', '2099-05']);
  });
});

// --- MF-42/T2: the due day of a subcategory's plan line ---
type DueCell = ReturnType<typeof lc> & { due_day: number | null };
// The API's three shapes: one line (currency and native), no line (UAH, native null), two lines (both null).
const due = (month: string, day: number | null): DueCell => ({ ...lc(month, '100.00', 'UAH', '100.00'), due_day: day });
const none = (month: string): DueCell => ({ ...lc(month, '0.00', 'UAH', null), due_day: null });
const two = (month: string, day: number | null): DueCell => ({ ...lc(month, '150.00', null, null), due_day: day });

const M1 = '2099-01';
const M2 = '2099-02';
const M3 = '2099-03';
const M4 = '2099-04';
const totals = [M1, M2, M3, M4].map((m) => cell(m, '1000.00'));

// open_month 2099-02: 2099-01 is closed.
const DUE: PlanData = {
  income: [],
  income_total: [],
  left: [],
  months: [M1, M2, M3, M4],
  open_month: M2,
  categories: [
    {
      category: 'Subscriptions',
      cells: totals,
      subcategories: [
        { subcategory: 'Music', cells: [due(M1, 3), due(M2, 15), due(M3, 20), due(M4, 20)] },
        { subcategory: 'Video', cells: [due(M1, null), due(M2, null), due(M3, null), due(M4, null)] },
        { subcategory: 'Cloud', cells: [due(M1, 8), none(M2), due(M3, 20), due(M4, 25)] },
        { subcategory: 'News', cells: [due(M1, null), due(M2, null), due(M3, 9), due(M4, 9)] },
        { subcategory: 'Ended', cells: [due(M1, 4), none(M2), none(M3), none(M4)] },
        { subcategory: 'Gaps', cells: [none(M1), due(M2, 6), none(M3), due(M4, 6)] },
        { subcategory: 'Split', cells: [none(M1), two(M2, 7), none(M3), none(M4)] },
        { subcategory: null, cells: [none(M1), due(M2, 11), none(M3), none(M4)] },
      ],
    },
  ],
  total: totals,
};

type DuePut = { url: string; init: RequestInit; body: unknown };

function renderDue(opts: { put?: () => Response | Promise<Response> } = {}) {
  const puts: DuePut[] = [];
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'PUT') {
      puts.push({ url, init, body: JSON.parse(String(init.body)) as unknown });
      return Promise.resolve((opts.put ?? (() => json({ updated: 1 })))());
    }
    return Promise.resolve(url.startsWith('/api/plan') ? json(DUE) : json({}, 404));
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/plan?currency=UAH']}>
        <PlanScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { puts, invalidate };
}

const openRows = async () => {
  const g = await grid();
  await userEvent.click(within(g).getByRole('button', { name: /Subscriptions/ }));
  return g;
};
const nameCell = (g: HTMLElement, sub: string) => within(g).getByText(sub).closest('td') as HTMLElement;
const dueButton = (g: HTMLElement, sub: string) => within(nameCell(g, sub)).getByRole('button', { name: new RegExp(`^Due day for ${sub}: `) });
const dueDialogName = (sub: string) => `Due day, Subscriptions · ${sub}`;
const openDue = async (sub: string) => {
  const g = await openRows();
  await userEvent.click(dueButton(g, sub));
  return screen.findByRole('dialog', { name: dueDialogName(sub) });
};
const dayBox = (d: HTMLElement) => within(d).getByRole('combobox', { name: 'Day' });
const fromBox = (d: HTMLElement) => within(d).getByRole('combobox', { name: 'From month' });
const saveButton = (d: HTMLElement) => within(d).getByRole('button', { name: 'Save' });
// The switch may be pressed buttons or radios.
const chosen = (d: HTMLElement, name: string) => {
  const el = within(d).getByText(name).closest('button') as HTMLElement;
  return el.getAttribute('aria-pressed') ?? el.getAttribute('aria-checked');
};
const invalidated = (spy: { mock: { calls: unknown[][] } }) =>
  spy.mock.calls.map((c) => (c[0] as { queryKey: string[] }).queryKey[0]);
const dialogNames = () => screen.getAllByRole('dialog').map((d) => d.getAttribute('aria-label'));

describe('PlanScreen due day button (MF-42/T2)', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  it('shows the chip "day 15", the open month day, when a day is set', async () => {
    renderDue();
    const g = await openRows();
    expect(dueButton(g, 'Music').textContent?.trim()).toBe('day 15');
  });

  it('shows a calendar icon and no text when no day is set', async () => {
    renderDue();
    const g = await openRows();
    const button = dueButton(g, 'Video');
    expect(button.textContent?.trim()).toBe('');
    expect(button.querySelector('svg')).not.toBeNull();
  });

  it('shows the first later month day when the open month has no line', async () => {
    renderDue();
    const g = await openRows();
    expect(dueButton(g, 'Cloud').textContent?.trim()).toBe('day 20');
  });

  it('shows "not set" when the open month has a line without a day, though a later month has one', async () => {
    renderDue();
    const g = await openRows();
    expect(dueButton(g, 'News')).toHaveAccessibleName('Due day for News: not set');
  });

  it('counts a month with lines in two currencies as having a line', async () => {
    renderDue();
    const g = await openRows();
    expect(dueButton(g, 'Split').textContent?.trim()).toBe('day 7');
  });

  it('has no button on a row with no line in the open month or later', async () => {
    renderDue();
    const g = await openRows();
    expect(dueButton(g, 'Music')).toBeInTheDocument();
    expect(within(nameCell(g, 'Ended')).queryByRole('button')).toBeNull();
  });

  it('has no due day button on a category row', async () => {
    renderDue();
    const g = await openRows();
    expect(dueButton(g, 'Music')).toBeInTheDocument();
    expect(within(rowWith(g, 'Subscriptions')).getAllByRole('button')).toHaveLength(1); // the toggle
  });

  it('has no due day button on the Total row', async () => {
    renderDue();
    const g = await openRows();
    expect(dueButton(g, 'Music')).toBeInTheDocument();
    expect(within(rowWith(g, 'Total planned')).queryAllByRole('button')).toHaveLength(0);
  });

  it('names a set button "Due day for Music: day 15"', async () => {
    renderDue();
    const g = await openRows();
    expect(within(g).getByRole('button', { name: 'Due day for Music: day 15' })).toBeInTheDocument();
  });

  it('names an unset button "Due day for Video: not set"', async () => {
    renderDue();
    const g = await openRows();
    expect(within(g).getByRole('button', { name: 'Due day for Video: not set' })).toBeInTheDocument();
  });
});

describe('PlanScreen due day popover (MF-42/T2)', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  it('is named "Due day, <Category> · <Subcategory>"', async () => {
    renderDue();
    const g = await openRows();
    await userEvent.click(dueButton(g, 'Video'));
    expect(screen.getByRole('dialog')).toHaveAccessibleName('Due day, Subscriptions · Video');
  });

  it('opens with Day = the shown day', async () => {
    renderDue();
    expect(dayBox(await openDue('Music'))).toHaveTextContent(/^15$/);
  });

  it('opens with Day = "No day" when none is set', async () => {
    renderDue();
    expect(dayBox(await openDue('Video'))).toHaveTextContent(/^No day$/);
  });

  it('opens with From month = the open month', async () => {
    renderDue();
    expect(fromBox(await openDue('Music'))).toHaveTextContent(M2);
  });

  it('opens with From month = the first later month with a line, and its day', async () => {
    renderDue();
    const d = await openDue('Cloud');
    expect(fromBox(d)).toHaveTextContent(M3);
    expect(dayBox(d)).toHaveTextContent(/^20$/);
  });

  it('opens with "Every month from this one" chosen', async () => {
    renderDue();
    const d = await openDue('Music');
    expect(chosen(d, 'Every month from this one')).toBe('true');
    expect(chosen(d, 'Only this month')).toBe('false');
  });

  it('lists "No day" and 1 to 31 under Day', async () => {
    renderDue();
    const d = await openDue('Music');
    const options = await listOptions(userEvent.setup(), dayBox(d));
    expect(options).toEqual(['No day', ...Array.from({ length: 31 }, (_, i) => String(i + 1))]);
  });

  it('lists no closed month under From month', async () => {
    renderDue();
    const d = await openDue('Music');
    expect(await listOptions(userEvent.setup(), fromBox(d))).toEqual([M2, M3, M4]);
  });

  it('lists only the months in which this row has a line under From month', async () => {
    renderDue();
    const d = await openDue('Gaps');
    expect(await listOptions(userEvent.setup(), fromBox(d))).toEqual([M2, M4]);
  });

  it('notes that day 31 is the last day of a shorter month', async () => {
    renderDue();
    expect(within(await openDue('Music')).getByText('Day 31 is the last day of a shorter month.')).toBeInTheDocument();
  });

  it('notes that plan amounts do not change', async () => {
    renderDue();
    expect(within(await openDue('Music')).getByText('Plan amounts do not change.')).toBeInTheDocument();
  });
});

describe('PlanScreen due day saving (MF-42/T2)', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => localStorage.clear());

  const body = (subcategory: string, due_day: number | null, forward = true) => ({
    month: M2,
    category: 'Subscriptions',
    subcategory,
    due_day,
    forward,
  });

  it('Save sends one PUT /api/plan/due-day with the picked day', async () => {
    const { puts } = renderDue();
    const d = await openDue('Video');
    await pickOption(userEvent.setup(), dayBox(d), '12');
    await userEvent.click(saveButton(d));
    expect(puts.map((p) => [p.url, p.body])).toStrictEqual([['/api/plan/due-day', body('Video', 12)]]);
  });

  it('"No day" is sent as due_day null', async () => {
    const { puts } = renderDue();
    const d = await openDue('Music');
    await pickOption(userEvent.setup(), dayBox(d), 'No day');
    await userEvent.click(saveButton(d));
    expect(puts.map((p) => p.body)).toStrictEqual([body('Music', null)]);
  });

  it('"Only this month" is sent as forward false', async () => {
    const { puts } = renderDue();
    const d = await openDue('Music');
    await userEvent.click(within(d).getByText('Only this month'));
    await userEvent.click(saveButton(d));
    expect(puts.map((p) => p.body)).toStrictEqual([body('Music', 15, false)]);
  });

  it('sends the month picked under From month', async () => {
    const { puts } = renderDue();
    const d = await openDue('Music');
    await pickOption(userEvent.setup(), fromBox(d), M3);
    await userEvent.click(saveButton(d));
    expect(puts.map((p) => (p.body as { month: string }).month)).toEqual([M3]);
  });

  it('a double click on Save sends once', async () => {
    const { puts } = renderDue({ put: () => new Promise<Response>(() => undefined) });
    const d = await openDue('Music');
    await userEvent.dblClick(saveButton(d));
    expect(puts).toHaveLength(1);
  });

  it('a successful save closes the popover', async () => {
    renderDue();
    const d = await openDue('Music');
    await userEvent.click(saveButton(d));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('a successful save refetches plan and cycle', async () => {
    const { invalidate } = renderDue();
    const d = await openDue('Music');
    await userEvent.click(saveButton(d));
    await waitFor(() => expect(invalidated(invalidate)).toEqual(expect.arrayContaining(['plan', 'cycle'])));
  });

  it('a failed save keeps the popover open with the error text', async () => {
    renderDue({ put: () => json({ detail: 'no plan line for this subcategory' }, 400) });
    const d = await openDue('Music');
    await userEvent.click(saveButton(d));
    expect(await within(d).findByRole('alert')).toHaveTextContent('no plan line for this subcategory');
    expect(screen.getByRole('dialog', { name: dueDialogName('Music') })).toBeInTheDocument();
  });

  // Keyboard only: a mouse press outside would dismiss the first popover by itself.
  const pressEnter = async (el: HTMLElement) => {
    el.focus();
    await userEvent.keyboard('{Enter}');
  };

  it('opening it closes an open amount editor', async () => {
    renderDue();
    const g = await openRows();
    await userEvent.click(within(g).getByRole('button', { name: `Edit Video, ${M2}` }));
    await pressEnter(dueButton(g, 'Music'));
    expect(dialogNames()).toEqual([dueDialogName('Music')]);
  });

  it('opening an amount editor closes it', async () => {
    renderDue();
    const g = await openRows();
    await userEvent.click(dueButton(g, 'Music'));
    await pressEnter(within(g).getByRole('button', { name: `Edit Video, ${M2}` }));
    expect(dialogNames()).toEqual([`Plan amount for Video, ${M2}`]);
  });

  const saveThenOpenAmountEditor = async () => {
    let answer: (r: Response) => void = () => undefined;
    renderDue({ put: () => new Promise<Response>((resolve) => (answer = resolve)) });
    const g = await openRows();
    await userEvent.click(dueButton(g, 'Music'));
    await userEvent.click(saveButton(screen.getByRole('dialog', { name: dueDialogName('Music') })));
    await pressEnter(within(g).getByRole('button', { name: `Edit Video, ${M2}` }));
    return { answer: (r: Response) => answer(r), amount: screen.getByRole('dialog', { name: `Plan amount for Video, ${M2}` }) };
  };

  it('another editor does not close it while the save is pending, and a failure is shown', async () => {
    const { answer } = await saveThenOpenAmountEditor();
    const d = screen.getByRole('dialog', { name: dueDialogName('Music') });
    answer(json({ detail: 'no plan line for this subcategory' }, 400));
    expect(await within(d).findByRole('alert')).toHaveTextContent('no plan line for this subcategory');
  });

  it('a success after another editor opened closes it and leaves focus in that editor', async () => {
    const { answer, amount } = await saveThenOpenAmountEditor();
    expect(screen.getByRole('dialog', { name: dueDialogName('Music') })).toBeInTheDocument();
    expect(amount).toContainElement(document.activeElement as HTMLElement);
    answer(json({ updated: 1 }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: dueDialogName('Music') })).toBeNull());
    expect(amount).toContainElement(document.activeElement as HTMLElement);
  });

  it('a line with no subcategory is sent as an empty string', async () => {
    const { puts } = renderDue();
    await userEvent.click(saveButton(await openDue('No subcategory')));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body).toEqual({ month: M2, category: 'Subscriptions', subcategory: '', due_day: 11, forward: true });
  });

  it('a press on its own button does not close it while the save is pending', async () => {
    renderDue({ put: () => new Promise<Response>(() => undefined) });
    const g = await openRows();
    await userEvent.click(dueButton(g, 'Music'));
    await userEvent.click(saveButton(screen.getByRole('dialog', { name: dueDialogName('Music') })));
    await userEvent.click(dueButton(g, 'Music'));
    expect(screen.getByRole('dialog', { name: dueDialogName('Music') })).toBeInTheDocument();
  });

  it('Cancel closes the popover and sends nothing', async () => {
    const { puts } = renderDue();
    const d = await openDue('Video');
    await pickOption(userEvent.setup(), dayBox(d), '12');
    await userEvent.click(within(d).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(puts).toHaveLength(0);
  });
});


// --- MF-51/T1: months stand apart, changed amounts carry a pill ---
const chg = (month: string, amount: string, change?: string | null) => ({
  month,
  amount,
  currency: 'UAH',
  native: amount,
  ...(change === undefined ? {} : { change }),
});
const CHG: PlanData = {
  income: [],
  income_total: [],
  left: [],
  months: ['2099-01', '2099-02', '2099-03'],
  open_month: '2099-02',
  categories: [
    {
      category: 'Food',
      cells: [chg('2099-01', '1700.00', null), chg('2099-02', '5700.00', '4000.00'), chg('2099-03', '5700.00', '0.00')],
      subcategories: [
        { subcategory: 'Groceries', cells: [chg('2099-01', '1000.00', null), chg('2099-02', '5000.00', '4000.00'), chg('2099-03', '1000.00', '-4000.00')] },
        { subcategory: 'Markets', cells: [chg('2099-01', '200.00', null), chg('2099-02', '200.00', '0.00'), chg('2099-03', '200.40', '0.40')] },
        { subcategory: 'Bakery', cells: [chg('2099-01', '500.00', null), chg('2099-02', '0.00', '-500.00'), chg('2099-03', '1234.60', '1234.60')] },
        { subcategory: 'Sweets', cells: [chg('2099-01', '10.00'), chg('2099-02', '20.00'), chg('2099-03', '30.00', '10.00')] },
      ],
    },
  ],
  total: [chg('2099-01', '1710.00', null), chg('2099-02', '5720.00', '4010.00'), chg('2099-03', '6930.00', '0.00')],
};

describe('MF-51 change against the month before', () => {
  const show = async (view = 'UAH') => {
    stubFetch(() => json(CHG));
    renderScreen('?currency=' + view);
    const g = await grid();
    await userEvent.click(within(g).getByRole('button', { name: /Food/ }));
    return g;
  };
  // column 0 is the name
  const tdOf = (row: HTMLElement, month: string) => row.querySelectorAll('td')[1 + CHG.months.indexOf(month)] as HTMLElement;
  const sub = (g: HTMLElement, name: string, month: string) => tdOf(within(g).getByText(name).closest('tr') as HTMLElement, month);
  const catTd = (g: HTMLElement, month: string) =>
    tdOf(within(g).getByRole('button', { name: /Food/ }).closest('tr') as HTMLElement, month);
  const pill = (td: HTMLElement) => td.querySelector('.plan-change');
  const part = (td: HTMLElement, cls: string) => td.querySelector('.plan-change .' + cls);
  const classes = (td: HTMLElement) => ({ same: td.classList.contains('is-same'), changed: td.classList.contains('is-changed') });
  const GROUP = String.fromCodePoint(0x202f);

  it('MF-51: a higher amount has a pill with ▲ and the difference, both hidden from a screen reader', async () => {
    const td = sub(await show(), 'Groceries', '2099-02');
    expect(pill(td)).not.toBeNull();
    expect(part(td, 'plan-change-arrow')?.textContent?.trim()).toBe('▲');
    expect(part(td, 'plan-change-num')?.textContent?.trim()).toBe('4' + GROUP + '000');
    expect(part(td, 'plan-change-arrow')).toHaveAttribute('aria-hidden');
    expect(part(td, 'plan-change-num')).toHaveAttribute('aria-hidden');
  });

  it('MF-51: a lower amount has a pill with ▼ and the difference without a minus', async () => {
    const td = sub(await show(), 'Groceries', '2099-03');
    expect(pill(td)).not.toBeNull();
    expect(part(td, 'plan-change-arrow')?.textContent?.trim()).toBe('▼');
    expect(part(td, 'plan-change-num')?.textContent?.trim()).toBe('4' + GROUP + '000');
  });

  it.each([
    ['0', 'Markets', '2099-02'],
    ['null', 'Markets', '2099-01'],
    ['missing', 'Sweets', '2099-02'],
  ])('MF-51: no pill when change is %s', async (_, name, month) => {
    const g = await show();
    expect(pill(sub(g, 'Groceries', '2099-02')), 'positive control').not.toBeNull();
    expect(pill(sub(g, name, month))).toBeNull();
  });

  it('MF-51: the pill rounds to whole units, and a difference under 1 keeps two decimals', async () => {
    const g = await show();
    expect(part(sub(g, 'Bakery', '2099-03'), 'plan-change-num')?.textContent?.trim()).toBe('1' + GROUP + '235');
    expect(part(sub(g, 'Markets', '2099-03'), 'plan-change-num')?.textContent?.trim()).toBe('0.40');
  });

  it('MF-51: an amount that drops to 0.00 has a ▼ pill', async () => {
    const td = sub(await show(), 'Bakery', '2099-02');
    expect(pill(td)).not.toBeNull();
    expect(part(td, 'plan-change-arrow')?.textContent?.trim()).toBe('▼');
    expect(part(td, 'plan-change-num')?.textContent?.trim()).toBe('500');
  });

  it('MF-51: in view All the pill has no ≈ and no currency sign', async () => {
    const td = sub(await show('ALL'), 'Groceries', '2099-02');
    expect(td.textContent).toContain('≈'); // positive control: the amount itself
    expect(pill(td)).not.toBeNull();
    expect(pill(td)?.textContent).not.toMatch(/[≈₴$]/);
    expect(pill(td)?.getAttribute('aria-label')).not.toMatch(/[≈₴$]/);
  });

  it('MF-51: the pill is an image named "more than" or "less than" the month before', async () => {
    const g = await show();
    expect(within(sub(g, 'Groceries', '2099-02')).queryByRole('img', { name: /^4\s000 more than 2099-01$/ })).not.toBeNull();
    expect(within(sub(g, 'Groceries', '2099-03')).queryByRole('img', { name: /^4\s000 less than 2099-02$/ })).not.toBeNull();
  });

  it('MF-51: subcategory cells are is-same, is-changed, or neither when change is null or missing', async () => {
    const g = await show();
    expect(classes(sub(g, 'Markets', '2099-02'))).toEqual({ same: true, changed: false });
    expect(classes(sub(g, 'Groceries', '2099-02'))).toEqual({ same: false, changed: true });
    expect(classes(sub(g, 'Groceries', '2099-03'))).toEqual({ same: false, changed: true });
    expect(classes(sub(g, 'Markets', '2099-01'))).toEqual({ same: false, changed: false });
    expect(classes(sub(g, 'Sweets', '2099-02'))).toEqual({ same: false, changed: false });
  });

  it('MF-51: a category row follows the same rule', async () => {
    const g = await show();
    expect(classes(catTd(g, '2099-01'))).toEqual({ same: false, changed: false });
    expect(classes(catTd(g, '2099-02'))).toEqual({ same: false, changed: true });
    expect(classes(catTd(g, '2099-03'))).toEqual({ same: true, changed: false });
    expect(pill(catTd(g, '2099-02'))).not.toBeNull();
    expect(pill(catTd(g, '2099-03'))).toBeNull();
  });

  it('MF-51: the total row is "Total planned" and has neither class and no pill', async () => {
    const g = await show();
    const total = g.querySelector('tr.plan-total') as HTMLElement;
    expect(total.querySelector('td')?.textContent).toBe('Total planned');
    for (const m of CHG.months) {
      expect(classes(tdOf(total, m))).toEqual({ same: false, changed: false });
      expect(pill(tdOf(total, m))).toBeNull();
    }
  });

  it('MF-51: the pill stands before the amount button, outside it, and the button keeps its name', async () => {
    const td = sub(await show(), 'Groceries', '2099-02');
    const button = within(td).getByRole('button');
    expect(button).toHaveAccessibleName('Edit Groceries, 2099-02');
    expect(button.textContent).toBe(money('5000.00', 'UAH'));
    const p = pill(td);
    expect(p).not.toBeNull();
    expect(button.contains(p)).toBe(false);
    expect((p as Element).compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('MF-51: each month header holds a .plan-month with the month alone, data-open-month stays on the th', async () => {
    const g = await show();
    const heads = within(g).getAllByRole('columnheader').slice(1);
    expect(heads.map((h) => h.querySelector('.plan-month')?.textContent)).toEqual(CHG.months);
    expect(heads.map((h) => h.textContent)).toEqual(CHG.months);
    expect(heads.map((h) => h.hasAttribute('data-open-month'))).toEqual([false, true, false]);
    expect(g.querySelector('.plan-month[data-open-month]')).toBeNull();
  });
});

// --- MF-51/T2: expected income on top, the left amount in each month header ---
const inc = (month: string, amount: string, change: string | null = null) => ({ month, amount, currency: 'UAH', native: amount, change });
const INC_MONTHS = ['2099-01', '2099-02', '2099-03'];
const perMonth = (a: string, b: string, c: string) => [a, b, c].map((amount, i) => ({ month: INC_MONTHS[i] as string, amount, change: null }));
const INCOME: PlanData = {
  months: INC_MONTHS,
  open_month: '2099-02',
  categories: [
    { category: 'Food', cells: perMonth('1000.00', '1000.00', '1000.00'), subcategories: [] },
    { category: 'Rent', cells: perMonth('300.00', '300.00', '300.00'), subcategories: [] },
  ],
  total: perMonth('1300.00', '1300.00', '1300.00'),
  income: [
    { subcategory: 'Main job', cells: [inc('2099-01', '900.00'), inc('2099-02', '900.00', '0.00'), inc('2099-03', '900.00', '0.00')] },
    { subcategory: 'Side job', cells: [inc('2099-01', '4200.50'), inc('2099-02', '200.00', '-4000.50'), inc('2099-03', '400.00', '200.00')] },
  ],
  income_total: perMonth('5100.50', '1100.00', '1300.00'),
  left: perMonth('3800.50', '-200.00', '0.00'),
};
const NO_INCOME: PlanData = { ...INCOME, income: [], income_total: perMonth('0.00', '0.00', '0.00'), left: [] };

describe('MF-51 expected income and what is left', () => {
  const show = async (data: PlanData = INCOME, view = 'UAH') => {
    stubFetch(() => json(data));
    renderScreen('?currency=' + view);
    return grid();
  };
  const firstCells = (g: HTMLElement) => bodyRows(g).map((r) => r.querySelector('td')?.textContent?.trim().toLowerCase() ?? '');
  const rowNamed = (g: HTMLElement, name: string) =>
    bodyRows(g).find((r) => r.querySelector('td')?.textContent?.trim() === name) as HTMLElement | undefined;
  const incomeTotal = (g: HTMLElement) =>
    bodyRows(g).filter((r) => !r.classList.contains('plan-section') && r.querySelector('td')?.textContent?.trim() === 'Expected income')[0];
  const tdOf = (row: HTMLElement | undefined, month: string) => row?.querySelectorAll('td')[1 + INC_MONTHS.indexOf(month)] as HTMLElement;
  const cards = (g: HTMLElement) => within(g).getAllByRole('columnheader').slice(1).map((h) => h.querySelector('.plan-month') as HTMLElement);
  const leftTexts = (g: HTMLElement) => cards(g).map((c) => c.querySelector('.plan-left')?.textContent);

  it('MF-51: rows go label, sources, income total, spending label, categories, total planned; the count is spending only', async () => {
    const g = await show();
    expect(firstCells(g)).toEqual(['expected income', 'main job', 'side job', 'expected income', 'planned spending', 'food', 'rent', 'total planned']);
    const rows = bodyRows(g);
    expect([0, 4].map((i) => rows[i]?.classList.contains('plan-section'))).toEqual([true, true]);
    expect(rows.filter((r) => r.classList.contains('plan-section'))).toHaveLength(2);
    expect(g.querySelector('.chip-count')?.textContent).toBe('2');
  });

  it('MF-51: a source row shows its amounts and the total row shows income_total', async () => {
    const g = await show();
    expect(tdOf(rowNamed(g, 'Side job'), '2099-01')?.textContent).toContain(money('4200.50', 'UAH'));
    const total = incomeTotal(g);
    expect(INC_MONTHS.map((m) => tdOf(total, m)?.textContent)).toEqual(['5100.50', '1100.00', '1300.00'].map((v) => money(v, 'UAH')));
  });

  it('MF-51: each month header shows the left amount and "left after plan": plus, minus, and 0 with no sign', async () => {
    const g = await show();
    expect(leftTexts(g)).toEqual([signed('3800.50', 'UAH'), signed('-200.00', 'UAH'), money('0.00', 'UAH')]);
    expect(cards(g).map((c) => c.textContent)).toEqual(
      INC_MONTHS.map((m, i) => m + [signed('3800.50', 'UAH'), signed('-200.00', 'UAH'), money('0.00', 'UAH')][i] + 'left after plan'),
    );
    expect(cards(g).map((c) => c.querySelector('.plan-left-note')?.textContent)).toEqual(Array(3).fill('left after plan'));
    expect(cards(g).map((c) => c.querySelector('.plan-left')?.classList.contains('is-plus'))).toEqual([true, false, false]);
  });

  it('MF-51: in view All the left amount has ≈ before the sign', async () => {
    const g = await show(INCOME, 'ALL');
    expect(leftTexts(g)).toEqual(['3800.50', '-200.00', '0.00'].map((v) => approx(signed(v, 'ALL'))));
  });

  it('MF-51: in view USD the left amount is in dollars', async () => {
    const g = await show(INCOME, 'USD');
    expect(leftTexts(g)).toEqual(['3800.50', '-200.00', '0.00'].map((v) => signed(v, 'USD')));
  });

  it('MF-51: only a short month has is-short on its card', async () => {
    const g = await show();
    expect(cards(g).map((c) => c.classList.contains('is-short'))).toEqual([false, true, false]);
  });

  it('MF-51: with left empty the header holds the month alone, the income rows still show', async () => {
    const g = await show({ ...INCOME, left: [] });
    expect(rowNamed(g, 'Main job'), 'positive control').toBeDefined();
    expect(cards(g).map((c) => c.textContent)).toEqual(INC_MONTHS);
  });

  it('MF-51: a source amount opens the editor and saves with category Income', async () => {
    const { puts } = renderEdit({ data: INCOME });
    const g = await grid();
    const td = tdOf(rowNamed(g, 'Side job'), '2099-02');
    expect(td).toBeDefined();
    await userEvent.click(within(td).getByRole('button', { name: 'Edit Side job, 2099-02' }));
    const d = await screen.findByRole('dialog', { name: 'Plan amount for Side job, 2099-02' });
    const input = within(d).getByRole('textbox', { name: 'Amount for Side job, 2099-02' });
    await userEvent.clear(input);
    await userEvent.type(input, '750');
    await userEvent.click(within(d).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]?.body).toEqual({ month: '2099-02', category: 'Income', subcategory: 'Side job', currency: 'UAH', amount: '750' });
  });

  it('MF-51: a changed source cell has the pill, the income total never has one', async () => {
    const data = { ...INCOME, income_total: INCOME.income_total.map((c) => ({ ...c, change: '10.00' })) };
    const g = await show(data);
    const td = tdOf(rowNamed(g, 'Side job'), '2099-02');
    expect(td).toBeDefined();
    expect(within(td).queryByRole('img', { name: /^4\s001 less than 2099-01$/ })).not.toBeNull();
    expect(td.classList.contains('is-changed')).toBe(true);
    const total = incomeTotal(g);
    expect(total).toBeDefined();
    expect(total?.querySelector('.plan-change, .is-changed, .is-same')).toBeNull();
  });

  it('MF-51: with no income at all there is the label row only', async () => {
    const g = await show(NO_INCOME);
    expect(firstCells(g)).toEqual(['expected income', 'planned spending', 'food', 'rent', 'total planned']);
  });

  it('MF-51: income planned only in the other currency keeps the total row with zeros', async () => {
    const zeros = perMonth('0.00', '0.00', '0.00');
    const g = await show({ ...NO_INCOME, income: [], income_total: zeros, left: perMonth('-10.00', '-10.00', '-10.00') });
    expect(firstCells(g)).toEqual(['expected income', 'expected income', 'planned spending', 'food', 'rent', 'total planned']);
  });

  it('MF-51: the empty state shows only with neither categories nor income', async () => {
    stubFetch(() => json({ ...INCOME, categories: [], total: perMonth('0.00', '0.00', '0.00') }));
    const first = renderScreen('?currency=UAH');
    await waitFor(() => expect(screen.queryByText('Loading…')).toBeNull());
    expect(screen.queryByText('No plan lines yet')).toBeNull();
    expect(screen.getByRole('region', { name: 'Plan ahead' })).toHaveTextContent('Side job');
    first.unmount();
    stubFetch(() => json({ ...NO_INCOME, categories: [] }));
    renderScreen('?currency=UAH');
    expect(await screen.findByText('No plan lines yet')).toBeInTheDocument();
  });

  it('MF-51: the dot of a source has the colour of the category Income', async () => {
    const meta = { ...META_C, category_colours: { ...CAT_COLOURS, Income: FOOD } };
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(['meta'], meta);
    stubFetch((url) => json(url.startsWith('/api/meta') ? meta : INCOME));
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/plan']}>
          <PlanScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const g = await grid();
    const dot = rowNamed(g, 'Side job')?.querySelector('td .cat-dot');
    expect(dot).toBeTruthy();
    await waitFor(() => expect(pairOf(dot)).toEqual([FOOD, FD.dBase]));
  });
});

describe('MF-51 Add income', () => {
  const CATS = {
    categories: [
      { category: 'Food', subcategories: ['Groceries'] },
      { category: 'Income', subcategories: [null, 'Main job', 'Gifts'] },
    ],
  };
  function renderIncome() {
    const puts: Put[] = [];
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === 'PUT') {
        puts.push(JSON.parse(String(init.body)) as Put);
        return Promise.resolve(json(puts[puts.length - 1]));
      }
      if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
      return Promise.resolve(url.startsWith('/api/plan') ? json(INCOME) : json({}, 404));
    });
    renderScreen('?currency=UAH');
    return { puts };
  }
  const openIncome = async () => {
    const g = await grid();
    const button = within(g).queryByRole('button', { name: 'Add income' });
    expect(button).not.toBeNull();
    await userEvent.click(button as HTMLElement);
    return g;
  };
  const sources = async (g: HTMLElement) =>
    (await listOptions(userEvent, within(g).getByRole('combobox', { name: 'Source' }))).filter((n) => n !== 'Choose a source');

  it('MF-51: "Add income" opens a form with the text "Income" and no category select', async () => {
    renderIncome();
    const g = await openIncome();
    expect(within(g).queryByRole('combobox', { name: 'Category' })).toBeNull();
    expect(within(g).queryByRole('combobox', { name: 'Subcategory' })).toBeNull();
    expect(within(g).getByText('Income', { exact: true })).toBeInTheDocument();
    expect(within(g).getByRole('textbox', { name: 'Amount' })).toBeInTheDocument();
  });

  it('MF-51: the source select says "Choose a source" and Save waits for one', async () => {
    const { puts } = renderIncome();
    const g = await openIncome();
    const source = within(g).getByRole('combobox', { name: 'Source' });
    expect(source).toHaveTextContent('Choose a source');
    const save = within(g).getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled();
    await pickOption(userEvent, source, 'Gifts');
    expect(save).toBeEnabled();
    await userEvent.type(within(g).getByRole('textbox', { name: 'Amount' }), '125');
    await userEvent.click(save);
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toEqual({ month: '2099-02', category: 'Income', subcategory: 'Gifts', currency: 'UAH', amount: '125' });
  });

  it('MF-51: the source list joins the Income subcategories and the plan sources, without doubles or "No subcategory"', async () => {
    renderIncome();
    const g = await openIncome();
    await waitFor(async () => expect((await sources(g)).sort()).toEqual(['Gifts', 'Main job', 'Side job']));
  });

  it('MF-51: "Add a plan line" does not offer Income', async () => {
    renderIncome();
    const g = await openAdd();
    const category = within(g).getByLabelText('Category');
    await waitFor(async () => expect(await optionNames(category)).toContain('Food'));
    expect(await optionNames(category)).not.toContain('Income');
  });
});

describe('an old ?currency=USD with base EUR (MF-50/T5 A5)', () => {
  afterEach(() => {
    setBaseCurrency('UAH');
    localStorage.clear();
  });

  it('asks for /api/plan in the ALL view', async () => {
    setBaseCurrency('EUR');
    const fn = vi.fn<typeof fetch>(() => new Promise<Response>(() => undefined));
    vi.stubGlobal('fetch', fn);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/plan?currency=USD']}>
          <PlanScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).startsWith('/api/plan'))).toBe(true));
    const urls = fn.mock.calls.map((c) => String(c[0])).filter((u) => u.startsWith('/api/plan'));
    expect(urls.filter((u) => u.includes('currency=USD'))).toEqual([]);
  });
});

describe('PlanScreen with base EUR (MF-50/T5 A5, A6)', () => {
  beforeEach(() => setBaseCurrency('EUR'));
  afterEach(() => {
    setBaseCurrency('UAH');
    localStorage.clear();
  });

  it('shows the left amount with no ≈', async () => {
    const left = DATA.months.map((m) => cell(m, '10.00'));
    stubFetch(() => json({ ...DATA, left }));
    renderScreen();
    const g = await grid();
    const header = within(g).getAllByRole('columnheader')[1];
    expect(header).toHaveTextContent('left after plan');
    expect(header.textContent).not.toContain('≈');
  });

  it('shows the category cells with no ≈', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const g = await grid();
    expect(rowWith(g, 'Food').textContent).not.toContain('≈');
  });

  it('the add line form does not say UAH', async () => {
    renderAddLine(['2099-02'], '2099-02');
    const form = await openAddLine();
    const unit = form.querySelector('.field-suffix-unit');
    expect(unit?.textContent).toMatch(/^(EUR|€)$/);
  });

  it('saves a plan line in EUR', async () => {
    const puts = renderAddLine(['2099-02'], '2099-02');
    await saveLine('Only this month');
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].currency).toBe('EUR');
  });
});

// The add line control on its own: the page with no lines does not draw it yet.
function renderAddLine(months: string[], openMonth: string) {
  const puts: Put[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'PUT') {
        puts.push(JSON.parse(String(init.body)) as Put);
        return Promise.resolve(json(puts[puts.length - 1]));
      }
      const found = String(input).startsWith('/api/categories');
      return Promise.resolve(found ? json({ categories: [{ category: 'Food', subcategories: [] }] }) : json({}, 404));
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AddPlanLine months={months} openMonth={openMonth} />
    </QueryClientProvider>,
  );
  return puts;
}

async function openAddLine() {
  await userEvent.click(screen.getByRole('button', { name: 'Add a plan line' }));
  return screen.getByLabelText('Amount').closest('.al-card') as HTMLElement;
}

async function saveLine(scope: 'Only this month' | 'Every month from this one', month?: string) {
  await openAddLine();
  await pickOption(userEvent, screen.getByLabelText('Category'), 'Food');
  if (month) {
    await userEvent.click(screen.getByLabelText('Month'));
    const option = screen.queryByRole('option', { name: month });
    expect(option, 'month option ' + month).not.toBeNull();
    await userEvent.click(option as HTMLElement);
  }
  await userEvent.type(screen.getByLabelText('Amount'), '500');
  await userEvent.click(screen.getByRole('button', { name: scope }));
  await userEvent.click(screen.getByRole('button', { name: 'Save' }));
}

const monthsFrom = (year: number, month: number) =>
  Array.from({ length: 12 }, (_, i) => {
    const at = month - 1 + i;
    return `${year + Math.floor(at / 12)}-${String((at % 12) + 1).padStart(2, '0')}`;
  });

describe('Plan add line months (MF-50/T5 A8)', () => {
  it.each([
    ['2099-11', 2099, 11],
    ['2099-12', 2099, 12],
  ])('offers 12 months from the open month %s, over the end of the year', async (open, year, month) => {
    renderAddLine([open], open);
    await openAddLine();
    expect(await listOptions(userEvent, screen.getByLabelText('Month'))).toEqual(monthsFrom(year, month));
  });

  it('keeps a month of the page that is further than a year, and no month before the open one', async () => {
    renderAddLine(['2099-10', '2099-11', '2100-12'], '2099-11');
    await openAddLine();
    expect(await listOptions(userEvent, screen.getByLabelText('Month'))).toEqual([...monthsFrom(2099, 11), '2100-12']);
  });

  const sent = async (months: string[], month?: string) => {
    const puts = renderAddLine(months, '2099-11');
    await saveLine('Every month from this one', month);
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Save' })).toBeNull());
    return puts.map((p) => p.month);
  };

  it('"Every month" on an empty page writes the chosen month', async () => {
    expect(await sent([])).toEqual(['2099-11']);
  });

  it('"Every month" writes the chosen month and the months on the page after it, gaps kept', async () => {
    expect(await sent(['2099-11', '2099-12', '2100-03'], '2099-12')).toEqual(['2099-12', '2100-03']);
  });

  it('"Every month" with a chosen month the page lacks writes it and the later ones on the page', async () => {
    expect(await sent(['2099-11', '2100-03'], '2099-12')).toEqual(['2099-12', '2100-03']);
  });

  it('"Every month" with a chosen month past the page writes only it', async () => {
    expect(await sent(['2099-11'], '2100-02')).toEqual(['2100-02']);
  });
});

describe('PlanScreen with no lines at all (MF-50/T5 B1)', () => {
  const MONTHS_AHEAD = ['2099-02', '2099-03', '2099-04'];
  const EMPTY: PlanData = { months: MONTHS_AHEAD, categories: [], total: [], income: [], income_total: [], left: [], open_month: '2099-02' };
  const NO_MONTH: PlanData = { ...EMPTY, months: [], open_month: null };
  const one = (amount: string) => MONTHS_AHEAD.map((m) => ({ month: m, amount, currency: 'UAH', native: amount }));
  const FILLED: PlanData = {
    ...EMPTY,
    categories: [{ category: 'Food', cells: one('500.00'), subcategories: [] }],
    total: one('500.00'),
  };
  const CATS = { categories: [{ category: 'Food', subcategories: [] }, { category: 'Income', subcategories: ['Main job'] }] };

  function renderEmpty(data: PlanData = EMPTY, failFrom = Infinity) {
    const puts: Put[] = [];
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === 'PUT') {
        puts.push(JSON.parse(String(init.body)) as Put);
        if (puts.length >= failFrom) return Promise.resolve(json({ detail: 'the amount was not saved' }, 500));
        return Promise.resolve(json(puts[puts.length - 1]));
      }
      if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
      return Promise.resolve(url.startsWith('/api/plan') ? json(puts.length ? FILLED : data) : json({}, 404));
    });
    renderScreen('?currency=UAH');
    return { puts };
  }
  const card = (name: string) => screen.findByRole('region', { name });
  const emptyCard = () => card('No plan lines yet');

  it('with an open month: the title, the line and no grid', async () => {
    renderEmpty();
    const c = await emptyCard();
    expect(within(c).getByRole('heading', { level: 2, name: 'No plan lines yet' })).toBeInTheDocument();
    expect(within(c).getByText('Add what you expect to spend or get in a month.')).toBeInTheDocument();
    expect(within(c).queryByRole('link')).toBeNull();
    expect(screen.queryByRole('region', { name: 'Plan ahead' })).toBeNull();
  });

  it('with an open month: the card has both add buttons', async () => {
    renderEmpty();
    const c = await emptyCard();
    expect(within(c).getByRole('button', { name: 'Add a plan line' })).toBeInTheDocument();
    expect(within(c).getByRole('button', { name: 'Add income' })).toBeInTheDocument();
  });

  it('"Add a plan line" opens the form in the card with the open month', async () => {
    renderEmpty();
    const c = await emptyCard();
    await userEvent.click(within(c).getByRole('button', { name: 'Add a plan line' }));
    expect(within(c).getByLabelText('Category')).toBeInTheDocument();
    expect(within(c).getByLabelText('Month')).toHaveTextContent('2099-02');
    expect(within(c).getByLabelText('Amount')).toBeInTheDocument();
  });

  it('"Add income" opens the form in the card with the open month', async () => {
    renderEmpty();
    const c = await emptyCard();
    await userEvent.click(within(c).getByRole('button', { name: 'Add income' }));
    expect(within(c).getByLabelText('Source')).toBeInTheDocument();
    expect(within(c).getByLabelText('Month')).toHaveTextContent('2099-02');
  });

  it.each(['Add a plan line', 'Add income'])('Cancel after "%s" brings the buttons and the focus back', async (name) => {
    renderEmpty();
    const c = await emptyCard();
    await userEvent.click(within(c).getByRole('button', { name }));
    await userEvent.click(within(c).getByRole('button', { name: 'Cancel' }));
    expect(within(c).queryByLabelText('Amount')).toBeNull();
    expect(within(c).getByRole('button', { name: 'Add a plan line' })).toBeInTheDocument();
    expect(within(c).getByRole('button', { name: 'Add income' })).toBeInTheDocument();
    expect(within(c).getByRole('button', { name })).toHaveFocus();
  });

  it('after a save the grid shows the new line', async () => {
    const { puts } = renderEmpty();
    const c = await emptyCard();
    await userEvent.click(within(c).getByRole('button', { name: 'Add a plan line' }));
    await pickOption(userEvent, within(c).getByLabelText('Category'), 'Food');
    await userEvent.type(within(c).getByLabelText('Amount'), '500');
    await userEvent.click(within(c).getByRole('button', { name: 'Save' }));
    const g = await grid();
    expect(g).toHaveTextContent('Food');
    expect(puts).toHaveLength(1);
    expect(puts[0]).toMatchObject({ month: '2099-02', category: 'Food' });
    expect(screen.queryByText('No plan lines yet')).toBeNull();
    expect(within(g).getByRole('button', { name: 'Add a plan line' })).toHaveFocus();
  });

  it('a save that stops half way keeps the form, the amount and the error when the grid shows', async () => {
    renderEmpty(EMPTY, 2);
    const c = await emptyCard();
    await userEvent.click(within(c).getByRole('button', { name: 'Add a plan line' }));
    await pickOption(userEvent, within(c).getByLabelText('Category'), 'Food');
    await userEvent.type(within(c).getByLabelText('Amount'), '500');
    await userEvent.click(within(c).getByRole('button', { name: 'Every month from this one' }));
    await userEvent.click(within(c).getByRole('button', { name: 'Save' }));
    const g = await grid();
    expect(within(g).getByRole('alert')).toHaveTextContent('the amount was not saved');
    expect(within(g).getByLabelText('Amount')).toHaveValue('500');
  });

  it('with no open month: the title, the line and no add buttons', async () => {
    renderEmpty(NO_MONTH);
    const c = await card('A month comes first');
    expect(within(c).getByRole('heading', { level: 2, name: 'A month comes first' })).toBeInTheDocument();
    expect(within(c).getByText('Plan lines belong to a month, and no month is open yet. This cycle shows what to do next.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add a plan line' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Add income' })).toBeNull();
    expect(screen.queryByRole('region', { name: 'Plan ahead' })).toBeNull();
  });

  it('with no open month: one link, "Open This cycle", to /, looking like a secondary button', async () => {
    renderEmpty(NO_MONTH);
    const c = await card('A month comes first');
    const links = within(c).getAllByRole('link');
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAccessibleName('Open This cycle');
    expect(links[0]).toHaveAttribute('href', '/');
    expect(links[0]).toHaveClass('btn', 'btn-secondary');
  });

  it('a page with lines keeps the grid and has no empty page', async () => {
    renderEmpty(FILLED);
    expect(await grid()).toHaveTextContent('Food');
    expect(document.querySelector('.empty-page')).toBeNull();
    expect(screen.queryByText('No plan lines yet')).toBeNull();
    expect(screen.queryByText('A month comes first')).toBeNull();
  });
});
