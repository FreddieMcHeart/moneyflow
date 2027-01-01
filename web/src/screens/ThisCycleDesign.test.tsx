import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { noBank } from '../test/bankLoad';
import { openCategories } from '../test/openCategories';
import type { CycleScreen } from '../api';
import { money } from '../format';
import cycleUah from '../mocks/cycle.json';
import { ThisCycle, ThisCycleScreen } from './ThisCycle';

const UAH = cycleUah as unknown as CycleScreen;

function renderDesktop() {
  return render(
    <QueryClientProvider client={new QueryClient()}><MemoryRouter>
      <ThisCycle data={UAH} view="UAH" />
    </MemoryRouter></QueryClientProvider>,
  );
}

// money() uses a narrow no-break space, which getByText's default matcher normalises away
// in the node but not in the query, so match on the exact textContent of the smallest element.
function leafText(text: string) {
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent === text &&
    !Array.from(el.children).some((c) => c.textContent === text);
}

function panel(name: string): HTMLElement {
  const section = screen.getByRole('heading', { name }).closest('section');
  if (section === null) throw new Error('no panel for ' + name);
  return section;
}

describe('This cycle matches the MF-7 design (desktop, mock data)', () => {
  it('has the cycle heading and the dates line', () => {
    renderDesktop();
    expect(screen.getByRole('heading', { level: 1, name: 'November cycle' })).toBeInTheDocument();
    expect(screen.getByText('10 Nov – 9 Dec · day 19 of 30')).toBeInTheDocument();
  });

  it('labels the stat cards Planned and Left in plan', () => {
    renderDesktop();
    expect(screen.getByText('Planned')).toBeInTheDocument();
    expect(screen.getByText('Left in plan')).toBeInTheDocument();
  });

  it('shows left, over and paid chips and the subcategory rows in Plan vs actual', () => {
    renderDesktop();
    openCategories();
    const p = within(panel('Plan vs actual'));
    expect(p.getByText(leafText(money('4580.00', 'UAH') + ' left'))).toBeInTheDocument();
    expect(p.getByText(leafText('over ' + money('1240.00', 'UAH')))).toBeInTheDocument();
    expect(p.getAllByText('paid')).toHaveLength(2);
    expect(p.queryByText(leafText(money('0.50', 'UAH') + ' left'))).toBeNull();
    expect(p.getByText('Groceries')).toBeInTheDocument();
    expect(p.getByText('Market')).toBeInTheDocument();
  });

  it('shows the spent total in the donut centre and an amount per legend row', () => {
    renderDesktop();
    const d = within(panel('Where the money went'));
    expect(d.getByText(leafText(money('46830.00', 'UAH')))).toBeInTheDocument();
    expect(d.getByText('spent')).toBeInTheDocument();
    expect(d.getByText(leafText(money('13420.00', 'UAH')))).toBeInTheDocument();
  });

  it('gives Coming up rows the same row chrome as To review', () => {
    renderDesktop();
    const rows = panel('Coming up').querySelectorAll('li');
    expect(rows).toHaveLength(UAH.coming_up.length);
    for (const li of Array.from(rows)) expect(li).toHaveClass('row');
    for (const li of Array.from(rows)) expect(li.querySelector('.chip')).not.toBeNull();
  });

  it('marks the To review / Coming up columns, and only them, as cycle-lists (MF-42)', () => {
    const { container } = renderDesktop();
    const cols = Array.from(container.querySelectorAll('.cycle-cols'));
    expect(cols.map((c) => c.className)).toEqual(['cycle-cols', 'cycle-cols cycle-lists']);
  });

  it('keeps each list panel at its own height by CSS, only in cycle-lists (MF-42)', () => {
    const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    const aligned = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
      .filter((m) => /\.cycle-(cols|lists)/.test(m[1] ?? '') && /(^|;|\s)align-items\s*:\s*start\b/.test(m[2] ?? ''))
      .flatMap((m) => (m[1] ?? '').split(',').map((s) => s.trim()));
    expect(aligned.length, 'no align-items: start rule for .cycle-lists').toBeGreaterThan(0);
    for (const sel of aligned) expect(sel).toContain('.cycle-lists');
  });

  it('puts the bar of every Plan vs actual row after the chip, so it can span the full row', () => {
    renderDesktop();
    openCategories();
    const rows = panel('Plan vs actual').querySelectorAll('.row.cat');
    expect(rows.length).toBeGreaterThan(UAH.categories.length); // parents plus subcategory rows
    for (const li of Array.from(rows)) {
      const bar = li.querySelector(':scope > .bar');
      expect(bar).not.toBeNull();
      expect(li.querySelector(':scope > .chip-cat')).not.toBeNull();
    }
  });

  it('shows date, MCC and a View all link in To review, and no pick category control', () => {
    renderDesktop();
    const r = within(panel('To review'));
    expect(r.getByText('24 Nov')).toBeInTheDocument();
    expect(r.getByText('MCC 5411')).toBeInTheDocument();
    expect(r.getByRole('link', { name: 'View all' })).toHaveAttribute('href', '/transactions');
    expect(screen.queryByText(/pick category/i)).toBeNull();
  });
});

describe('This cycle stat width hint', () => {
  it('sets --chars on .stats-grid to the longest stat value length', () => {
    const data = { ...UAH, stats: { ...UAH.stats, left: '-1234567.89' } };
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}><MemoryRouter>
        <ThisCycle data={data} view="UAH" />
      </MemoryRouter></QueryClientProvider>,
    );
    const grid = container.querySelector('.stats-grid') as HTMLElement;
    expect(grid.style.getPropertyValue('--chars')).toBe('15');
  });
});

describe('This cycle edge cases', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('keeps the currency toggle when the cycle is empty', async () => {
    const empty: CycleScreen = { ...UAH, categories: [], pie: [], coming_up: [], to_review: [] };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(
          String(input) === '/api/bank-load'
            ? noBank()
            : new Response(JSON.stringify(empty), { status: 200, headers: { 'content-type': 'application/json' } }),
        ),
      ),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <ThisCycleScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole('heading', { level: 1, name: /cycle$/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /USD/ })).toBeInTheDocument();
  });

  it('names the cycle after headline.month, not headline.start', () => {
    const data = { ...UAH, headline: { ...UAH.headline, month: '2099-11', start: '2099-10-31' } };
    render(
      <QueryClientProvider client={new QueryClient()}><MemoryRouter>
        <ThisCycle data={data} view="UAH" />
      </MemoryRouter></QueryClientProvider>,
    );
    expect(screen.getByRole('heading', { level: 1, name: 'November cycle' })).toBeInTheDocument();
  });

  it('handles an open-ended cycle with no day, and a review row with no MCC (light shows the .chip-mcc "MCC none", MF-29/T4 V13)', () => {
    document.documentElement.dataset.theme = 'light';
    try {
    const row = { ...(UAH.to_review[0] as CycleScreen['to_review'][number]), mcc: null };
    const data = {
      ...UAH,
      headline: { ...UAH.headline, end: null, day: null, days_total: null },
      to_review: [row],
    };
    render(
      <QueryClientProvider client={new QueryClient()}><MemoryRouter>
        <ThisCycle data={data} view="UAH" />
      </MemoryRouter></QueryClientProvider>,
    );
    expect(screen.getByText('from 10 Nov')).toBeInTheDocument();
    expect(screen.getByText('MCC none')).toHaveClass('chip-mcc');
    } finally {
      delete document.documentElement.dataset.theme;
    }
  });
});
