import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, type CycleScreen } from '../api';
import { approx, money, signed, setBaseCurrency } from '../format';
import cycleAll from '../mocks/cycle.ALL.json';
import cycleUah from '../mocks/cycle.json';
import cycleUsd from '../mocks/cycle.USD.json';
import { at, doneLoad, noBank } from '../test/bankLoad';
import { openCategories } from '../test/openCategories';
import { stubSalaryApi, waiting } from '../test/salary';
import { ThisCycle, ThisCycleScreen } from './ThisCycle';

const UAH = cycleUah as unknown as CycleScreen;
const USD = cycleUsd as unknown as CycleScreen;
const ALL = cycleAll as unknown as CycleScreen;

function leafText(text: string) {
  // smallest element whose whole text is exactly `text`
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent?.trim() === text &&
    !Array.from(el.children).some((c) => c.textContent?.trim() === text);
}

function renderIn(ui: React.ReactElement) {
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
}

const MOBILE_QUERY = '(max-width: 639px)';

function stubMatchMedia(mobile: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: mobile && query.replace(/\s+/g, '') === MOBILE_QUERY.replace(/\s+/g, ''),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }));
}

function stubFetch(handler: (url: string) => Response, bank: () => Response = noBank) {
  const fn = vi.fn((input: RequestInfo | URL) =>
    Promise.resolve(String(input) === '/api/bank-load' ? bank() : handler(String(input))));
  vi.stubGlobal('fetch', fn);
  return fn;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

function renderScreen(search = '') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/' + search]}>
        <ThisCycleScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => stubMatchMedia(false));
afterEach(() => vi.unstubAllGlobals());

describe('ThisCycle (desktop, given data)', () => {
  it('shows Income, Plan, Spent and Left formatted by format.ts', () => {
    renderIn(<ThisCycle data={UAH} view="UAH" />);
    const s = UAH.stats;
    for (const v of [s.income, s.plan, s.spent, s.left]) {
      expect(screen.getAllByText(leafText(money(v, 'UAH'))).length).toBeGreaterThanOrEqual(1);
    }
  });

  it('shows the per-day-left figure and the percent of plan spent', () => {
    renderIn(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.per_day_left as string, 'UAH'))).length).toBeGreaterThanOrEqual(1);
    expect(document.body.textContent).toContain(String(UAH.stats.spent_pct_of_plan) + '%');
  });

  it('formats in dollars in the USD view', () => {
    renderIn(<ThisCycle data={USD} view="USD" />);
    expect(screen.getAllByText(leafText(money(USD.stats.income, 'USD'))).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(leafText(money(USD.stats.spent, 'USD'))).length).toBeGreaterThanOrEqual(1);
  });

  it('headline carries the month, the dates and day N of M', () => {
    renderIn(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('November cycle');
    expect(document.body.textContent).toMatch(new RegExp('day\\s+' + UAH.headline.day + '\\s+of\\s+' + UAH.headline.days_total, 'i'));
  });

  it('lists each category with its spent, and the To review rows with signed amounts', () => {
    renderIn(<ThisCycle data={UAH} view="UAH" />);
    for (const c of UAH.categories) {
      expect(screen.getAllByText(c.category).length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText(leafText(money(c.spent, 'UAH'))).length).toBeGreaterThanOrEqual(1);
    }
    for (const t of UAH.to_review) {
      expect(screen.getByText(t.description)).toBeInTheDocument();
      expect(screen.getByText(leafText(signed(t.amount, 'UAH')))).toBeInTheDocument();
    }
  });

  it('marks plan-only lines with the no-spending chip and nothing else', () => {
    const { container } = renderIn(<ThisCycle data={UAH} view="UAH" />);
    openCategories();
    const bakery = screen.getByText('Bakery').closest('li') as HTMLElement;
    expect(bakery).toHaveTextContent('no spending yet');
    const savings = screen.getByText('Savings').closest('li') as HTMLElement;
    expect(savings).toHaveTextContent('no spending yet');
    expect(container.querySelectorAll('.chip-none')).toHaveLength(2);
  });

  it('renders a donut for the pie (role img) with a legend row per slice', () => {
    renderIn(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getByRole('img', { name: /donut|pie|share/i })).toBeInTheDocument();
    for (const slice of UAH.pie) {
      // category row + legend; "Other" is a pie-only bucket, so the legend alone
      expect(screen.getAllByText(slice.label).length).toBeGreaterThanOrEqual(slice.label === 'Other' ? 1 : 2);
    }
  });

  it('has a Coming up panel with a heading', () => {
    renderIn(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getByRole('heading', { name: /coming up/i })).toBeInTheDocument();
  });

  it('puts ≈ on plan figures in ALL only: stat Plan and category plan', () => {
    const { unmount } = renderIn(<ThisCycle data={ALL} view="ALL" />);
    expect(screen.getAllByText(leafText(approx(money(ALL.stats.plan, 'ALL')))).length).toBeGreaterThanOrEqual(1);
    const firstCat = ALL.categories[0];
    expect(screen.getAllByText(leafText(approx(money(firstCat?.plan as string, 'ALL')))).length).toBeGreaterThanOrEqual(1);
    // spent, income and left carry no ≈ (Answer E1)
    for (const v of [ALL.stats.income, ALL.stats.spent, ALL.stats.left]) {
      expect(screen.getAllByText(leafText(money(v, 'ALL'))).length).toBeGreaterThanOrEqual(1);
    }
    unmount();
    renderIn(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.plan, 'UAH'))).length).toBeGreaterThanOrEqual(1); // positive control
    expect(document.body.textContent).not.toContain('≈');
  });

  it('has no write controls', () => {
    const { container } = renderIn(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.income, 'UAH'))).length).toBeGreaterThanOrEqual(1); // positive control
    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input[type="text"], input:not([type]), textarea')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(screen.queryAllByRole('button', { name: /save|delete|edit|add/i })).toHaveLength(0);
  });
});

describe('ThisCycle To review in the ALL view', () => {
  it('shows amount_uah, not the native amount, for a USD row in ALL', () => {
    const base = ALL.to_review[0] as (typeof ALL.to_review)[number];
    const row = { ...base, description: 'Mock USD refund', amount: '-12.00', currency: 'USD', amount_uah: '-498.00' };
    const data = { ...ALL, to_review: [row] } as unknown as CycleScreen;
    renderIn(<ThisCycle data={data} view="ALL" />);
    expect(screen.getByText('Mock USD refund')).toBeInTheDocument();
    expect(screen.getByText(leafText('−498 ₴'))).toBeInTheDocument();
    expect(screen.queryByText(leafText('−12 ₴'))).toBeNull();
  });
});

describe('ThisCycleScreen (fetch through react-query, QueryState)', () => {
  it('renders the fetched cycle and calls /api/cycle with the currency from the URL', async () => {
    const fetchFn = stubFetch(() => json(ALL));
    renderScreen('?currency=ALL');
    expect((await screen.findAllByText(leafText(approx(money(ALL.stats.plan, 'ALL'))))).length).toBeGreaterThanOrEqual(1);
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/cycle') && u.includes('currency=ALL'))).toBe(true);
  });

  it.each([['desktop', false], ['mobile', true]] as const)(
    'keeps the title and the stat cards for a cycle with income and no categories or rows (%s)',
    async (_, mobile) => {
      stubMatchMedia(mobile);
      const bare: CycleScreen = { ...USD, stats: { ...USD.stats, income: '6000.00' }, categories: [], pie: [], coming_up: [], to_review: [] };
      stubFetch(() => json(bare));
      const { container } = renderScreen('?currency=USD');
      expect(await screen.findByRole('heading', { level: 1, name: /cycle$/ })).toBeInTheDocument();
      expect(container.querySelectorAll('.stat-card')).toHaveLength(4);
      expect(screen.getAllByText(leafText(money('6000.00', 'USD'))).length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByRole('group', { name: 'Currency' })).toHaveLength(1);
      const panels = Array.from(container.querySelectorAll('.panel'));
      expect(panels.length).toBeGreaterThanOrEqual(3);
      for (const p of panels) expect(p.querySelector('.empty-state'), p.querySelector('h2')?.textContent ?? '').not.toBeNull();
    },
  );

  it('shows the error message and a Retry button when the fetch fails (AC5), and refetches on click', async () => {
    let calls = 0;
    stubFetch(() => {
      calls += 1;
      return calls === 1 ? json({ detail: 'store unavailable' }, 503) : json(UAH);
    });
    renderScreen();
    expect(await screen.findByText('store unavailable')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect((await screen.findAllByText(leafText(money(UAH.stats.income, 'UAH')))).length).toBeGreaterThanOrEqual(1);
  });

  it('shows the empty state, not an error, when /api/cycle answers 404 and the URL has no ?month= (AC5, T7)', async () => {
    stubFetch(() => json({ detail: 'no such month' }, 404));
    renderScreen();
    expect(await screen.findByText('Load your bank rows')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
  });

  it('keeps the error state when /api/cycle answers 404 for an explicit ?month= (T7)', async () => {
    stubFetch(() => json({ detail: 'no such month' }, 404));
    renderScreen('?month=2026-01');
    expect(await screen.findByText('no such month')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });

  it('chooses the desktop layout when (max-width: 639px) does not match', async () => {
    stubMatchMedia(false);
    stubFetch(() => json(UAH));
    const { container } = renderScreen();
    await screen.findAllByText(leafText(money(UAH.stats.income, 'UAH')));
    expect(container.querySelector('[data-layout="desktop"]')).not.toBeNull();
    expect(container.querySelector('[data-layout="mobile"]')).toBeNull();
  });

  it('chooses the mobile layout when (max-width: 639px) matches', async () => {
    stubMatchMedia(true);
    stubFetch(() => json(UAH));
    const { container } = renderScreen();
    await screen.findAllByText(leafText(money(UAH.stats.income, 'UAH')));
    expect(container.querySelector('[data-layout="mobile"]')).not.toBeNull();
    expect(container.querySelector('[data-layout="desktop"]')).toBeNull();
  });
});

describe('ThisCycleScreen default currency', () => {
  it('requests /api/cycle with currency=ALL when the URL has no ?currency=', async () => {
    const fetchFn = stubFetch(() => json(ALL));
    renderScreen();
    await screen.findAllByText(leafText(money(ALL.stats.income, 'ALL')));
    const urls = fetchFn.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.startsWith('/api/cycle') && u.includes('currency=ALL'))).toBe(true);
  });
});

describe('MF-54/T4: the bank load card on This cycle', () => {
  const loaded = () => json(doneLoad(at(9, 7, 3, 0, 2020)));
  const WORDS = 'Bank loaded 9 Jan, 07:03';
  const follows = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

  it.each([['desktop', false], ['mobile', true]])('%s: stands under the headline, before the numbers', async (layout, mobile) => {
    stubMatchMedia(mobile);
    stubFetch(() => json(UAH), loaded);
    const { container } = renderScreen();
    const card = await screen.findByText(WORDS);
    expect(container.querySelector(`[data-layout="${layout}"]`)).toContainElement(card);
    expect(follows(screen.getByRole('heading', { level: 1 }), card)).toBe(true);
    expect(follows(card, screen.getAllByText(leafText(money(UAH.stats.income, 'UAH')))[0])).toBe(true);
  });

  it('stands before the salary card', async () => {
    stubSalaryApi({ meta: { waiting_salaries: [waiting()] }, bank: loaded });
    renderScreen();
    const card = await screen.findByText(WORDS);
    expect(follows(card, await screen.findByRole('button', { name: 'Choose month' }))).toBe(true);
  });

  it('is there with no open cycle', async () => {
    stubFetch(() => json({ detail: 'no such month' }, 404), loaded);
    renderScreen();
    expect(await screen.findByText(WORDS)).toBeInTheDocument();
  });

  it('a failed GET shows no card and leaves the screen', async () => {
    const fetchFn = stubFetch(() => json(UAH), () => json({ detail: 'boom' }, 500));
    renderScreen();
    expect(await screen.findByRole('button', { name: 'Food' })).toBeInTheDocument();
    await waitFor(() => expect(fetchFn.mock.calls.map((c) => String(c[0]))).toContain('/api/bank-load'));
    expect(screen.queryByText(/Bank loaded|Load now/)).toBeNull();
  });
});

describe('ThisCycleScreen: the window of a held row stays with its text', () => {
  const held = doneLoad(at(10, 7, 3), {
    held: [{ id: 't-1', description: 'Transfer to a card', day: '2030-01-09', amount: '250.00', currency: 'UAH', account: 'Blue card', reason: 'no_second_side', comment: '' }],
  });
  const typeReason = async () => {
    await userEvent.click(await screen.findByRole('button', { name: "Don't count" }));
    await userEvent.type(screen.getByRole('textbox', { name: 'Reason' }), 'paid in cash');
  };

  it('when the save fails and the cycle cannot be read again', async () => {
    let down = false;
    stubFetch(() => (down ? json({ detail: 'boom' }, 503) : json(UAH)), () => (down ? json({ detail: 'boom' }, 503) : json(held)));
    renderScreen();
    await typeReason();
    down = true;
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Reason' })).toHaveValue('paid in cash');
    expect(screen.getByRole('alert')).toHaveTextContent('Could not be saved, try again');
  });

  it('when a phone is turned', async () => {
    let wide = false;
    const listeners = new Set<() => void>();
    vi.stubGlobal('matchMedia', (query: string) => ({
      get matches() { return !wide && query.includes('max-width'); },
      media: query,
      addEventListener: (_: string, f: () => void) => listeners.add(f),
      removeEventListener: (_: string, f: () => void) => listeners.delete(f),
    }));
    stubFetch(() => json(UAH), () => json(held));
    renderScreen();
    await typeReason();
    expect(document.querySelector('[data-layout="desktop"]')).toBeNull();
    wide = true;
    act(() => listeners.forEach((f) => f()));
    expect(document.querySelector('[data-layout="desktop"]')).not.toBeNull();
    expect(screen.getByRole('textbox', { name: 'Reason' })).toHaveValue('paid in cash');
  });
});

describe('an old ?currency=USD with base EUR (MF-50/T5 A5)', () => {
  afterEach(() => {
    setBaseCurrency('UAH');
    localStorage.clear();
  });

  it('asks for /api/cycle in the ALL view', async () => {
    setBaseCurrency('EUR');
    const fn = vi.fn<typeof fetch>(() => new Promise<Response>(() => undefined));
    vi.stubGlobal('fetch', fn);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/?currency=USD']}>
          <ThisCycleScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).startsWith('/api/cycle'))).toBe(true));
    const urls = fn.mock.calls.map((c) => String(c[0])).filter((u) => u.startsWith('/api/cycle'));
    expect(urls.filter((u) => u.includes('currency=USD'))).toEqual([]);
  });
});

describe('ThisCycleScreen with no open cycle (MF-50/T5 B2)', () => {
  const TITLES = ['Give your salary a month', 'Your first month has not started', 'Load your bank rows'];
  const noCycle = () => json({ detail: 'no open cycle' }, 404);

  function renderEmpty(opts: Parameters<typeof stubSalaryApi>[0] = {}) {
    stubSalaryApi({ cycle: noCycle, ...opts });
    return renderScreen();
  }

  // meta answers as the test says; the cycle is a 404
  function renderMeta(meta: () => Promise<Response>, options: { retry: false | ((failures: number, error: Error) => boolean); retryDelay?: number } = { retry: false }) {
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/bank-load') return Promise.resolve(noBank());
      return url.startsWith('/api/meta') ? meta() : Promise.resolve(noCycle());
    }));
    const client = new QueryClient({ defaultOptions: { queries: options } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/']}>
          <ThisCycleScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    return client;
  }

  async function hint(title: string, lines: string[]) {
    const c = await screen.findByRole('region', { name: title });
    expect(within(c).getByRole('heading', { level: 2, name: title })).toBeInTheDocument();
    expect(Array.from(c.querySelectorAll('.empty-line'), (p) => p.textContent)).toEqual(lines);
    expect(document.querySelectorAll('.empty-page')).toHaveLength(1);
    for (const other of TITLES.filter((x) => x !== title)) expect(screen.queryByText(other)).toBeNull();
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
  }

  const SALARY_LINES = ['No month is open yet. It opens when you choose the month of the salary above.'];
  const LOAD_LINES = [
    'No month is open yet. The first salary on an income account opens one.',
    'The README says how to load a CSV file from your bank.',
  ];

  it('a waiting salary: "Give your salary a month"', async () => {
    renderEmpty({ meta: { waiting_salaries: [waiting()] } });
    await hint('Give your salary a month', SALARY_LINES);
  });

  it('calendar months: "Your first month has not started"', async () => {
    renderEmpty({ meta: { months_by: 'calendar' } });
    await hint('Your first month has not started', ['This page fills in when it does. You can load bank rows and sort them now.']);
  });

  it('salary months and nothing waiting: "Load your bank rows"', async () => {
    renderEmpty({ meta: { months_by: 'salary' } });
    await hint('Load your bank rows', LOAD_LINES);
  });

  it('a waiting salary wins over calendar months', async () => {
    renderEmpty({ meta: { months_by: 'calendar', waiting_salaries: [waiting()] } });
    await hint('Give your salary a month', SALARY_LINES);
  });

  it('meta failed: "Load your bank rows"', async () => {
    renderMeta(() => Promise.resolve(json({ detail: 'down' }, 500)));
    await hint('Load your bank rows', LOAD_LINES);
  });

  it('meta failed once and is still retrying: "Load your bank rows"', async () => {
    // as in App: a 404 is an answer, other errors are retried
    const retry = (failures: number, error: Error) => !(error instanceof ApiError && error.status === 404) && failures < 3;
    renderMeta(() => Promise.resolve(json({ detail: 'down' }, 500)), { retry, retryDelay: 60_000 });
    await hint('Load your bank rows', LOAD_LINES);
  });

  it('meta not answered yet: the loading state and no hint, then the right hint', async () => {
    let answer: (r: Response) => void = () => undefined;
    const client = renderMeta(() => new Promise<Response>((resolve) => { answer = resolve; }));
    await waitFor(() => expect(client.getQueryCache().findAll({ queryKey: ['cycle'] })[0]?.state.status).toBe('error'));
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(screen.getByRole('status')).toHaveTextContent('Loading…');
    for (const title of [...TITLES, 'Nothing here yet']) expect(screen.queryByText(title)).toBeNull();
    await act(async () => { answer(json({ waiting_salaries: [], months_by: 'calendar' })); });
    expect(await screen.findByRole('heading', { name: 'Your first month has not started' })).toBeInTheDocument();
    expect(screen.queryByText('Loading…')).toBeNull();
  });

  it('the page header is there once, with the currency toggle', async () => {
    renderEmpty();
    const h1 = await screen.findByRole('heading', { level: 1, name: 'This cycle' });
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(screen.getAllByRole('group', { name: 'Currency' })).toHaveLength(1);
    expect(h1.closest('header.page-head')).toContainElement(screen.getByRole('group', { name: 'Currency' }));
  });

  it('with a cycle there is still one level 1 heading and one currency toggle', async () => {
    stubFetch(() => json(UAH));
    renderScreen();
    await screen.findAllByText(leafText(money(UAH.stats.income, 'UAH')));
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(screen.getAllByRole('group', { name: 'Currency' })).toHaveLength(1);
    expect(document.querySelector('.empty-page')).toBeNull();
  });

  it('the header, then the bank load card, then the salary card, then the hint', async () => {
    const bank = () => json(doneLoad(at(10, 7, 0)));
    renderEmpty({ meta: { waiting_salaries: [waiting()] }, bank });
    const title = await screen.findByRole('heading', { name: 'Give your salary a month' });
    const load = await screen.findByRole('button', { name: /load now/i });
    const salary = await screen.findByRole('button', { name: 'Choose month' });
    const h1 = screen.getByRole('heading', { level: 1 });
    const follows = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(follows(h1, load)).toBe(true);
    expect(follows(load, salary)).toBe(true);
    expect(follows(salary, title)).toBe(true);
  });

  it('an open month that goes away leaves the hint and the salary card, not an empty page', async () => {
    let gone = false;
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/bank-load') return Promise.resolve(noBank());
      if (url.startsWith('/api/meta')) return Promise.resolve(json({ waiting_salaries: gone ? [waiting()] : [], months_by: 'salary' }));
      return Promise.resolve(gone ? noCycle() : json(UAH));
    }));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/']}>
          <ThisCycleScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findAllByText(leafText(money(UAH.stats.income, 'UAH')));
    gone = true;
    await act(async () => { await client.invalidateQueries(); });
    await hint('Give your salary a month', SALARY_LINES);
    expect(screen.getByRole('button', { name: 'Choose month' })).toBeInTheDocument();
  });

  it('meta failed and is asked again: the hint stays', async () => {
    let calls = 0;
    const client = renderMeta(() => (calls++ ? new Promise<Response>(() => undefined) : Promise.resolve(json({ detail: 'down' }, 500))));
    await hint('Load your bank rows', LOAD_LINES);
    await act(async () => { void client.invalidateQueries({ queryKey: ['meta'] }); await new Promise((r) => setTimeout(r, 20)); });
    expect(calls).toBe(2);
    await hint('Load your bank rows', LOAD_LINES);
  });

  it('a 404 for an explicit ?month= stays an error with no hint', async () => {
    stubSalaryApi({ cycle: noCycle, meta: { months_by: 'calendar' } });
    renderScreen('?month=2026-01');
    expect(await screen.findByText('no open cycle')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
    expect(document.querySelector('.empty-page')).toBeNull();
    for (const title of TITLES) expect(screen.queryByText(title)).toBeNull();
  });
});
