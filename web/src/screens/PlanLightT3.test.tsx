import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PlanScreen as PlanData } from '../api';
import { PlanScreen } from './Plan';

const cell = (month: string, amount: string) => ({ month, amount });

// Inline fixture. Total is deliberately NOT the sum of the categories (1000 + 300 != 7777).
const DATA: PlanData = {
  income: [],
  income_total: [],
  left: [],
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

describe('MF-27/T3 Plan light look', () => {
  it('row 29: the Plan section has class panel-plan', async () => {
    stubFetch(() => json(DATA));
    renderScreen();
    const section = await screen.findByRole('region', { name: 'Plan ahead' });
    expect(section.getAttribute('aria-labelledby')).toBe('plan-ahead');
    expect(section).toHaveClass('panel-plan');
  });
});
