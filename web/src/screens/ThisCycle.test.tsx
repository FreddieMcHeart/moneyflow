import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CycleScreen } from '../api';
import { approx, money, signed } from '../format';
import cycleAll from '../mocks/cycle.ALL.json';
import cycleUah from '../mocks/cycle.json';
import cycleUsd from '../mocks/cycle.USD.json';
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

function stubFetch(handler: (url: string) => Response) {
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
    render(<ThisCycle data={UAH} view="UAH" />);
    const s = UAH.stats;
    for (const v of [s.income, s.plan, s.spent, s.left]) {
      expect(screen.getAllByText(leafText(money(v, 'UAH'))).length).toBeGreaterThanOrEqual(1);
    }
  });

  it('shows the per-day-left figure and the percent of plan spent', () => {
    render(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.per_day_left as string, 'UAH'))).length).toBeGreaterThanOrEqual(1);
    expect(document.body.textContent).toContain(String(UAH.stats.spent_pct_of_plan) + '%');
  });

  it('formats in dollars in the USD view', () => {
    render(<ThisCycle data={USD} view="USD" />);
    expect(screen.getAllByText(leafText(money(USD.stats.income, 'USD'))).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(leafText(money(USD.stats.spent, 'USD'))).length).toBeGreaterThanOrEqual(1);
  });

  it('headline carries the month, the dates and day N of M', () => {
    render(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
    expect(document.body.textContent).toContain(UAH.headline.month);
    expect(document.body.textContent).toMatch(new RegExp('day\\s+' + UAH.headline.day + '\\s+of\\s+' + UAH.headline.days_total, 'i'));
  });

  it('lists each category with its spent, and the To review rows with signed amounts', () => {
    render(<ThisCycle data={UAH} view="UAH" />);
    for (const c of UAH.categories) {
      expect(screen.getAllByText(c.category).length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText(leafText(money(c.spent, 'UAH'))).length).toBeGreaterThanOrEqual(1);
    }
    for (const t of UAH.to_review) {
      expect(screen.getByText(t.description)).toBeInTheDocument();
      expect(screen.getByText(leafText(signed(t.amount, 'UAH')))).toBeInTheDocument();
    }
  });

  it('renders a donut for the pie (role img) with a legend row per slice', () => {
    render(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getByRole('img', { name: /donut|pie|share/i })).toBeInTheDocument();
    for (const slice of UAH.pie) {
      expect(screen.getAllByText(slice.label).length).toBeGreaterThanOrEqual(2); // category row + legend
    }
  });

  it('has a Coming up panel with a heading', () => {
    render(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getByRole('heading', { name: /coming up/i })).toBeInTheDocument();
  });

  it('puts ≈ on plan figures in ALL only: stat Plan and category plan', () => {
    const { unmount } = render(<ThisCycle data={ALL} view="ALL" />);
    expect(screen.getAllByText(leafText(approx(money(ALL.stats.plan, 'ALL')))).length).toBeGreaterThanOrEqual(1);
    const firstCat = ALL.categories[0];
    expect(screen.getAllByText(leafText(approx(money(firstCat?.plan as string, 'ALL')))).length).toBeGreaterThanOrEqual(1);
    // spent, income and left carry no ≈ (Answer E1)
    for (const v of [ALL.stats.income, ALL.stats.spent, ALL.stats.left]) {
      expect(screen.getAllByText(leafText(money(v, 'ALL'))).length).toBeGreaterThanOrEqual(1);
    }
    unmount();
    render(<ThisCycle data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.plan, 'UAH'))).length).toBeGreaterThanOrEqual(1); // positive control
    expect(document.body.textContent).not.toContain('≈');
  });

  it('has no write controls', () => {
    const { container } = render(<ThisCycle data={UAH} view="UAH" />);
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
    render(<ThisCycle data={data} view="ALL" />);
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

  it('shows QueryState empty copy for a cycle with no categories and no rows', async () => {
    const empty: CycleScreen = { ...UAH, categories: [], pie: [], coming_up: [], to_review: [] };
    stubFetch(() => json(empty));
    renderScreen();
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument();
  });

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
