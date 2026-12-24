import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../palette.fixture.json';
import type { PlanScreen as PlanData } from '../api';
import { PlanScreen } from './Plan';

// MF-29/T6 (red): DOM side of t6-design.md decisions 3 and 4. Mock data only.
const cell = (month: string, amount: string) => ({ month, amount });
const FOOD = fixture.presets[2] as string;
const FD = (fixture.derived as Record<string, Record<string, string>>)[FOOD] as Record<string, string>;

const DATA: PlanData = {
  income: [],
  income_total: [],
  left: [],
  months: ['2099-01', '2099-02'],
  categories: [
    {
      category: 'Food',
      cells: [cell('2099-01', '1000.00'), cell('2099-02', '1100.50')],
      subcategories: [
        { subcategory: 'Groceries', cells: [cell('2099-01', '800.00'), cell('2099-02', '850.25')] },
        { subcategory: 'Markets', cells: [cell('2099-01', '200.00'), cell('2099-02', '250.25')] },
      ],
    },
  ],
  total: [cell('2099-01', '1000.00'), cell('2099-02', '1100.50')],
  open_month: null,
};
const META = { months: ['2099-01'], open_month: '2099-01', categories: ['Food'], to_review_count: 0, today: '2099-01-10', category_colours: { Food: FOOD } };

function renderScreen() {
  vi.stubGlobal('fetch', (input: RequestInfo | URL) =>
    Promise.resolve(new Response(JSON.stringify(String(input).startsWith('/api/meta') ? META : DATA), { status: 200, headers: { 'content-type': 'application/json' } })),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(['meta'], META);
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
  vi.stubGlobal('matchMedia', () => ({ matches: false, media: '', onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }));
});
afterEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  vi.unstubAllGlobals();
});

describe('MF-29/T6 decision 4: the Plan header has no eyebrow', () => {
  it.each(['light', 'dark'] as const)('%s: no "Spending forecast" text', async (theme) => {
    setTheme(theme);
    renderScreen();
    await screen.findByRole('heading', { level: 1, name: 'Plan' });
    expect(screen.queryByText('Spending forecast')).toBeNull();
  });
});

describe('MF-29/T6 decision 3: the stripe runs over an expanded group', () => {
  it('each sub row carries the category colour as --cat on the row or its first cell', async () => {
    renderScreen();
    const region = await screen.findByRole('region', { name: 'Plan ahead' });
    const food = within(region).getByRole('button', { name: /Food/ });
    await waitFor(() => expect(food.closest('td')?.style.getPropertyValue('--cat-l')).toBe(FOOD));
    expect(food.closest('td')?.style.getPropertyValue('--cat-d')).toBe(FD.dBase);
    await userEvent.click(food);
    const subs = Array.from(region.querySelectorAll('tr.plan-sub'));
    expect(subs).toHaveLength(2);
    const pair = (tr: Element, p: string) => (tr as HTMLElement).style.getPropertyValue(p) || ((tr.querySelector('td') as HTMLElement).style.getPropertyValue(p) || '(unset)');
    expect(subs.map((tr) => pair(tr, '--cat-l'))).toEqual([FOOD, FOOD]);
    expect(subs.map((tr) => pair(tr, '--cat-d'))).toEqual([FD.dBase, FD.dBase]);
  });
});
