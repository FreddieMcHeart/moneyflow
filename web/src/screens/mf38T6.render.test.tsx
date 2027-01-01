import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { noBank } from '../test/bankLoad';
import App from '../App';
import type { CycleScreen, MonthsScreen as MonthsData } from '../api';
import cycleUah from '../mocks/cycle.json';
import monthsUah from '../mocks/months.json';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { MobileTabBar } from '../shell/MobileTabBar';
import { ThemeToggle } from '../shell/ThemeToggle';
import { ComingUp } from './ComingUp';
import { CategoriesPanel } from './cyclePanels';
import { ThisCycle, ThisCycleScreen } from './ThisCycle';
import { MonthsScreen } from './Months';

// MF-38/T6: the kit on This cycle, Months and the shell (render half). Spec: t6-kit-notes.md.
const CYCLE = cycleUah as unknown as CycleScreen;
const MONTHS = monthsUah as unknown as MonthsData;

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });

function stubMatchMedia() {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }));
}

function wrap(ui: React.ReactElement, path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

// Buttons that are neither a .btn nor inside a .segmented, named by their label.
function strayButtons(root: ParentNode): string[] {
  return Array.from(root.querySelectorAll('button'))
    .filter((b) => !b.classList.contains('btn') && b.closest('.segmented') === null)
    // The whole-row opener of a category: not a control with a button look.
    .filter((b) => !b.matches('button.row-open[aria-expanded]'))
    .map((b) => (b.getAttribute('aria-label') ?? b.textContent ?? '').trim() + ' [' + b.className + ']');
}

beforeEach(() => {
  localStorage.clear();
  stubMatchMedia();
  vi.stubGlobal('fetch', vi.fn((url: RequestInfo | URL) => Promise.resolve(String(url) === '/api/bank-load' ? noBank() : json(String(url).includes('months') ? MONTHS : CYCLE))));
});
afterEach(() => vi.unstubAllGlobals());

describe('MF-38/T6 render: buttons', () => {
  it('C9: every <button> in the shell is a .btn or inside .segmented', () => {
    const { container } = wrap(<App />);
    const shell = container.querySelectorAll('.sidebar, .topbar, .tabbar');
    expect(shell.length).toBeGreaterThan(0);
    const stray = Array.from(shell).flatMap((el) => strayButtons(el));
    expect(stray).toEqual([]);
  });

  it('C9: every <button> on This cycle is a .btn or inside .segmented', async () => {
    const { container } = wrap(<ThisCycleScreen />);
    await waitFor(() => expect(container.querySelector('.panel')).not.toBeNull());
    expect(strayButtons(container)).toEqual([]);
  });

  it('C9: every <button> on Months is a .btn or inside .segmented', async () => {
    const { container } = wrap(<MonthsScreen />, '/months');
    await waitFor(() => expect(container.querySelector('.panel')).not.toBeNull());
    expect(strayButtons(container)).toEqual([]);
  });
});

describe('MF-38/T6 render: segmented toggles', () => {
  it('§5a segmented: CurrencyToggle renders its three buttons inside .segmented, not .toggle', () => {
    const { container } = wrap(<CurrencyToggle />);
    const seg = container.querySelector('.segmented');
    expect(seg).not.toBeNull();
    expect(seg?.querySelectorAll('button')).toHaveLength(3);
    expect(container.querySelector('.toggle')).toBeNull();
  });

  it('§5a segmented: ThemeToggle renders inside .segmented', () => {
    const { container } = wrap(<ThemeToggle />);
    const seg = container.querySelector('.segmented');
    expect(seg).not.toBeNull();
    expect(seg?.querySelectorAll('button').length).toBeGreaterThan(0);
  });
});

describe('MF-38/T6 render: stat cards', () => {
  it('§5a stat card / C10: This cycle shows 4 elements with class stat-card', () => {
    const { container } = wrap(<ThisCycle data={CYCLE} view="UAH" />);
    expect(container.querySelectorAll('.stat-card')).toHaveLength(4);
  });

  it('§5a stat card / C11: Months Averages shows 4 elements with class stat-card', async () => {
    const { container } = wrap(<MonthsScreen />, '/months');
    await waitFor(() => expect(container.querySelector('[aria-label="Averages"]')).not.toBeNull());
    expect(container.querySelectorAll('[aria-label="Averages"] .stat-card')).toHaveLength(4);
  });
});

describe('MF-38/T6 render: chips, empty state, labels', () => {
  it('V10: the "unplanned" chip in Plan vs actual is the neutral chip (chip-none), as "no spending yet" is', () => {
    const data: CycleScreen = {
      ...CYCLE,
      categories: [{ category: 'Food', plan: '0.00', spent: '120.00', left: '-120.00', state: 'unplanned', count: 3, subcategories: [] }],
    };
    wrap(<CategoriesPanel data={data} view="UAH" />);
    const chip = screen.getByText('unplanned');
    expect(chip.classList.contains('chip-cat')).toBe(true);
    expect(chip.classList.contains('chip-none')).toBe(true);
    expect(chip.getAttribute('style') ?? '').not.toMatch(/--cat-(tint|ink)/);
  });

  it('V21: Coming up with 0 items shows one empty line (MF-42: everything made or closed)', () => {
    wrap(<ComingUp data={{ ...CYCLE, coming_up: [], due_set: true }} view="ALL" />);
    expect(screen.getByText('Every payment with a due day is made or closed.')).toBeInTheDocument();
  });

  it('V26: the tab bar labels equal the sidebar labels', () => {
    wrap(<MobileTabBar />);
    const labels = screen.getAllByRole('link').map((a) => (a.textContent ?? '').trim());
    expect(labels).toEqual(['This cycle', 'Months', 'Transactions', 'Plan', 'Categories', 'Accounts']);
  });
});
