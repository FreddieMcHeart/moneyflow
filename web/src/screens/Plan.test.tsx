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
  '--cat-over-d': FD.dStrong as string,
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

const TOKEN_KEY = 'mf-write-token';
const NO_TOKEN_MSG = 'Enter the write token to save';

type Put = { month: string; category: string; subcategory: string; currency: string; amount: string };

function renderEdit(opts: { data?: PlanData; token?: string | null; put?: () => Response } = {}) {
  if (opts.token !== null) localStorage.setItem(TOKEN_KEY, opts.token ?? 'tok-1');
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
    expect(within(rowWith(g, 'Total')).queryAllByRole('button')).toHaveLength(0);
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

  it('Enter in the input saves: PUT /api/plan with the bearer token and the line', async () => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Markets', '2099-02');
    const input = within(td).getByRole('textbox');
    await userEvent.clear(input);
    await userEvent.type(input, '12.5{Enter}');
    await waitFor(() => expect(puts).toHaveLength(1));
    expect((puts[0].init.headers as Record<string, string>).authorization).toBe('Bearer tok-1');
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

  it('sends subcategory "" for a null subcategory', async () => {
    const { puts } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'No subcategory', '2099-03');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].body.subcategory).toBe('');
  });

  it('with no token stored shows the message, disables Save and sends nothing', async () => {
    const { puts } = renderEdit({ token: null });
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    expect(within(td).getByText(NO_TOKEN_MSG)).toBeInTheDocument();
    expect(within(td).getByRole('button', { name: 'Save' })).toBeDisabled();
    await userEvent.type(within(td).getByRole('textbox'), '{Enter}');
    expect(puts).toHaveLength(0);
  });

  it('on success invalidates plan, cycle and months and closes the editor', async () => {
    const { puts, invalidate } = renderEdit();
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole('textbox')).toBeNull());
    const keys = invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] } | undefined)?.queryKey?.[0]);
    expect(keys).toEqual(expect.arrayContaining(['plan', 'cycle', 'months']));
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
    expect(localStorage.getItem(TOKEN_KEY)).toBe('tok-1');
    expect(invalidate).not.toHaveBeenCalled();
  });

  it('on 401 clears the stored token and shows the 401 detail', async () => {
    const { puts } = renderEdit({ put: () => json({ detail: 'write token missing or wrong' }, 401) });
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(await screen.findByRole('alert')).toHaveTextContent('write token missing or wrong');
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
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

  it('Save reads the token at save time', async () => {
    const { puts } = renderEdit({ token: 'token-A' });
    const g = await grid();
    await expandFood(g);
    const td = await openEditor(g, 'Groceries', '2099-02');
    localStorage.setItem(TOKEN_KEY, 'token-B');
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect((puts[0].init.headers as Record<string, string>).authorization).toBe('Bearer token-B');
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

  it('1: with no token the editor shows a password "Write token" input and a Keep token button, Save disabled', async () => {
    const { td } = await open({ token: null });
    const field = within(td).getByLabelText('Write token');
    expect(field).toHaveAttribute('type', 'password');
    expect(td.querySelector('.plan-editor')).toContainElement(field);
    expect(within(td).getByRole('button', { name: 'Keep token' })).toBeInTheDocument();
    expect(within(td).getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('2: with a token stored the editor shows no Write token input', async () => {
    const { td } = await open();
    expect(within(td).queryByLabelText('Write token')).toBeNull();
    expect(within(td).queryByRole('button', { name: 'Keep token' })).toBeNull();
  });

  it('3a: typing a token and clicking Keep token stores it trimmed, hides the field, enables Save, and the PUT carries it', async () => {
    const { td, puts } = await open({ token: null });
    await userEvent.type(within(td).getByLabelText('Write token'), '  typed-tok  ');
    await userEvent.click(within(td).getByRole('button', { name: 'Keep token' }));
    expect(localStorage.getItem(TOKEN_KEY)).toBe('typed-tok');
    expect(within(td).queryByLabelText('Write token')).toBeNull();
    const save = within(td).getByRole('button', { name: 'Save' });
    expect(save).toBeEnabled();
    await userEvent.click(save);
    await waitFor(() => expect(puts).toHaveLength(1));
    expect((puts[0].init.headers as Record<string, string>).authorization).toBe('Bearer typed-tok');
  });

  it('3b: Enter in the token input keeps the token', async () => {
    const { td } = await open({ token: null });
    await userEvent.type(within(td).getByLabelText('Write token'), 'enter-tok{Enter}');
    expect(localStorage.getItem(TOKEN_KEY)).toBe('enter-tok');
    expect(within(td).queryByLabelText('Write token')).toBeNull();
    expect(within(td).getByRole('button', { name: 'Save' })).toBeEnabled();
  });

  it('3c: an empty or blank token does nothing', async () => {
    const { td } = await open({ token: null });
    await userEvent.type(within(td).getByLabelText('Write token'), '   ');
    await userEvent.click(within(td).getByRole('button', { name: 'Keep token' }));
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(within(td).getByLabelText('Write token')).toBeInTheDocument();
    expect(within(td).getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('4: after a 401 the token is cleared, the detail shows, and the token field shows again', async () => {
    const { td, puts } = await open({ put: () => json({ detail: 'write token missing or wrong' }, 401) });
    expect(within(td).queryByLabelText('Write token')).toBeNull();
    await userEvent.click(within(td).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(await screen.findByRole('alert')).toHaveTextContent('write token missing or wrong');
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(within(td).getByLabelText('Write token')).toBeInTheDocument();
  });

  it('5: the no-token hint reads "Enter the write token to save", sits in the token row as plan-editor-note, not under the buttons', async () => {
    const { td } = await open({ token: null });
    const hint = within(td).getByText('Enter the write token to save');
    expect(hint).toHaveClass('plan-editor-note');
    const tokenRow = within(td).getByLabelText('Write token').closest('.plan-editor-row-token, .plan-editor-row, div') as HTMLElement;
    expect(tokenRow).toContainElement(hint);
    expect(tokenRow).toContainElement(within(td).getByRole('button', { name: 'Keep token' }));
    expect(tokenRow).not.toContainElement(within(td).getByRole('button', { name: 'Save' }));
  });

  it('6: amount input, currency label, Save and Cancel share one .plan-editor-row; token row and error are separate rows', async () => {
    const { td } = await open({ token: null });
    const amount = within(td).getByRole('textbox');
    const row = amount.closest('.plan-editor-row') as HTMLElement;
    expect(row).not.toBeNull();
    expect(within(row).getByText('UAH')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Save' }).closest('.plan-editor-row')).toBe(row);
    expect(within(row).getByRole('button', { name: 'Cancel' }).closest('.plan-editor-row')).toBe(row);
    expect(within(row).queryByLabelText('Write token')).toBeNull();
    expect(within(row).queryByRole('button', { name: 'Keep token' })).toBeNull();
    expect(td.querySelectorAll('.plan-editor-row').length).toBeGreaterThanOrEqual(2);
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

  it('7: Save, Cancel and Keep token carry btn; Save also btn-primary', async () => {
    const { td } = await open({ token: null });
    const save = within(td).getByRole('button', { name: 'Save' });
    expect(save.className).toBe('btn btn-primary');
    expect(within(td).getByRole('button', { name: 'Cancel' }).className).toBe('btn btn-ghost');
    expect(within(td).getByRole('button', { name: 'Keep token' }).className).toBe('btn btn-secondary');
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

  it('c: with no token there is exactly one .plan-editor-token, also a .plan-editor-row, with the input and Keep token as direct children', async () => {
    const { td } = await open({ token: null });
    const all = td.querySelectorAll('.plan-editor-token');
    expect(all).toHaveLength(1);
    const tok = all[0] as HTMLElement;
    expect(tok).toHaveClass('plan-editor-row');
    const input = within(td).getByLabelText('Write token');
    expect(input).toHaveAttribute('type', 'password');
    expect(input).toHaveAttribute('placeholder', 'Write token');
    expect(input.parentElement).toBe(tok);
    expect(within(td).getByRole('button', { name: 'Keep token' }).parentElement).toBe(tok);
  });

  it('d: with no token the hint is a direct child of .plan-editor-token', async () => {
    const { td } = await open({ token: null });
    const tok = td.querySelector('.plan-editor-token') as HTMLElement;
    expect(tok).not.toBeNull();
    expect(within(td).getByText('Enter the write token to save').parentElement).toBe(tok);
  });

  it('e: with a stored token there is no .plan-editor-token', async () => {
    const { td } = await open();
    expect(td.querySelector('.plan-editor')).not.toBeNull();
    expect(td.querySelector('.plan-editor-token')).toBeNull();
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
  opts: { data?: PlanData; token?: string | null; put?: (n: number, body: Put) => Response; afterPut?: PlanData } = {},
) {
  if (opts.token !== null) localStorage.setItem(TOKEN_KEY, opts.token ?? 'tok-1');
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

  it('offers only the open month and later, the open month selected', async () => {
    renderAdd();
    const g = await openAdd();
    const month = within(g).getByLabelText('Month');
    expect(await optionNames(month)).toEqual(['2099-02', '2099-03']);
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

  it('Save is disabled while no token is stored, and the field shows the hint', async () => {
    const { puts } = renderAdd({ token: null });
    const g = await openAdd();
    await pickCategory(g, 'Food');
    expect(within(g).getByRole('button', { name: 'Save' })).toBeDisabled();
    expect(within(g).getByLabelText('Write token')).toBeInTheDocument();
    expect(within(g).getByRole('button', { name: 'Keep token' })).toBeInTheDocument();
    expect(within(g).getByText(NO_TOKEN_MSG)).toBeInTheDocument();
    expect(puts).toHaveLength(0);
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

  it('a 401 clears the token', async () => {
    const { puts } = renderAdd({ put: () => json({ detail: 'write token missing or wrong' }, 401) });
    const g = await openAdd();
    await pickCategory(g, 'Food');
    await userEvent.type(within(g).getByLabelText('Amount'), '500');
    await userEvent.click(within(g).getByRole('button', { name: 'Only this month' }));
    await userEvent.click(within(g).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(await screen.findByRole('alert')).toHaveTextContent('write token missing or wrong');
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(within(g).getByLabelText('Write token')).toBeInTheDocument();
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
    const keys = invalidate.mock.calls.map((c) => JSON.stringify((c[0] as { queryKey: unknown }).queryKey));
    expect(keys).toEqual(expect.arrayContaining(['["plan"]', '["cycle"]', '["months"]']));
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
    await waitFor(() => {
      const keys = invalidate.mock.calls.map((c) => JSON.stringify((c[0] as { queryKey: unknown }).queryKey));
      expect(keys).toEqual(expect.arrayContaining(['["plan"]', '["cycle"]', '["months"]']));
    });
  });
});

// MF-26/T1 fixture. open_month 2099-02. Cafe: UAH 100.00 in 01, 02, 04, 05; no line in 03 (currency UAH, native null).
// Fuel: UAH line in 02, no cell in 03, USD line in 04, two lines (currency null) in 05.
const FORWARD: PlanData = {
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
const keysOf = (invalidate: { mock: { calls: unknown[][] } }) =>
  invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] } | undefined)?.queryKey?.[0]);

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
    await waitFor(() => expect(keysOf(invalidate)).toEqual(expect.arrayContaining(['plan', 'cycle', 'months'])));
    expect(puts).toHaveLength(2);
  });

  it('a 401 mid-run clears the token', async () => {
    let n = 0;
    const { puts, td } = await openFwd('Cafe', '2099-02', {
      put: () => (++n === 2 ? json({ detail: 'write token missing or wrong' }, 401) : json({ month: '2099-02', category: 'Food', subcategory: 'Cafe', currency: 'UAH', amount: '1.00' })),
    });
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(2));
    await waitFor(() => expect(localStorage.getItem(TOKEN_KEY)).toBeNull());
    expect(puts).toHaveLength(2);
  });

  it('on success the editor closes and invalidateQueries runs 3 times, once per key', async () => {
    const { puts, invalidate, g, td } = await openFwd('Cafe', '2099-02');
    await setAmount(td(), '250');
    await chooseEvery(td());
    await save(td());
    await waitFor(() => expect(puts).toHaveLength(4));
    await waitFor(() => expect(within(fwdCell(g, 'Cafe', '2099-02')).queryByRole('textbox')).toBeNull());
    expect(invalidate).toHaveBeenCalledTimes(3);
    expect([...keysOf(invalidate)].sort()).toEqual(['cycle', 'months', 'plan']);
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

function renderDue(opts: { token?: null; put?: () => Response | Promise<Response> } = {}) {
  if (opts.token !== null) localStorage.setItem(TOKEN_KEY, 'tok-1');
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
    expect(within(rowWith(g, 'Total')).queryAllByRole('button')).toHaveLength(0);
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

  it('with no token stored it asks for the token and Save is disabled', async () => {
    renderDue({ token: null });
    const d = await openDue('Music');
    expect(within(d).getByLabelText('Write token')).toBeInTheDocument();
    expect(within(d).getByText(NO_TOKEN_MSG)).toBeInTheDocument();
    expect(saveButton(d)).toBeDisabled();
  });

  it('after Keep token, Save sends with that token', async () => {
    const { puts } = renderDue({ token: null });
    const d = await openDue('Music');
    await userEvent.type(within(d).getByLabelText('Write token'), 'tok-9');
    await userEvent.click(within(d).getByRole('button', { name: 'Keep token' }));
    await userEvent.click(saveButton(d));
    expect(puts.map((p) => (p.init.headers as Record<string, string>).authorization)).toEqual(['Bearer tok-9']);
  });

  it('a 401 answer drops the stored token and asks for it again', async () => {
    renderDue({ put: () => json({ detail: 'write token missing or wrong' }, 401) });
    const d = await openDue('Music');
    await userEvent.click(saveButton(d));
    expect(await within(d).findByLabelText('Write token')).toBeInTheDocument();
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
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
