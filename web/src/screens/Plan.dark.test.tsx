import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PlanScreen as PlanData } from '../api';
import { PlanScreen } from './Plan';

const cell = (month: string, amount: string) => ({ month, amount });

const DATA: PlanData = {
  months: ['2099-01', '2099-02', '2099-03'],
  categories: [
    {
      category: 'Food',
      cells: [cell('2099-01', '1000.00'), cell('2099-02', '1100.50'), cell('2099-03', '1200.00')],
      subcategories: [],
    },
  ],
  total: [cell('2099-01', '1000.00'), cell('2099-02', '1100.50'), cell('2099-03', '1200.00')],
  open_month: null,
};

function stubFetch(body: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })),
    ),
  );
}

function renderScreen() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/plan']}>
        <PlanScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function setTheme(t: 'light' | 'dark') {
  localStorage.setItem('moneyflow-theme', t);
  document.documentElement.dataset.theme = t;
}

beforeEach(() => {
  localStorage.clear();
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
afterEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  vi.unstubAllGlobals();
});

describe('Plan page dark extras (MF-25/T4)', () => {
  it('dark: a "Spending forecast" line inside the page header, before the h1', async () => {
    setTheme('dark');
    stubFetch(DATA);
    renderScreen();
    const h1 = await screen.findByRole('heading', { level: 1, name: 'Plan' });
    const line = screen.queryByText('Spending forecast');
    expect(line).not.toBeNull();
    const header = h1.parentElement as HTMLElement;
    expect(header).toContainElement(line as HTMLElement);
    expect((line as HTMLElement).compareDocumentPosition(h1) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('light: no "Spending forecast" text anywhere (guard)', async () => {
    setTheme('light');
    stubFetch(DATA);
    renderScreen();
    await screen.findByRole('heading', { level: 1, name: 'Plan' });
    expect(screen.queryByText('Spending forecast')).toBeNull();
  });

  describe.each(['light', 'dark'] as const)('%s', (theme) => {
    it('open_month 2099-02: exactly one th has data-open-month, the 2099-02 one', async () => {
      setTheme(theme);
      stubFetch({ ...DATA, open_month: '2099-02' });
      const { container } = renderScreen();
      await screen.findByRole('region', { name: 'Plan ahead' });
      const marked = Array.from(container.querySelectorAll('th')).filter((th) => th.hasAttribute('data-open-month'));
      expect(marked).toHaveLength(1);
      expect(marked[0].textContent).toBe('2099-02');
    });

    it('open_month null: no header has data-open-month (guard)', async () => {
      setTheme(theme);
      stubFetch({ ...DATA, open_month: null });
      const { container } = renderScreen();
      await screen.findByRole('region', { name: 'Plan ahead' });
      expect(container.querySelectorAll('th[data-open-month]')).toHaveLength(0);
    });
  });
});
