import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CycleScreen } from '../api';
import cycleMock from '../mocks/cycle.json';
import { CategoriesPanel, StatCards } from './cyclePanels';

// MF-29/T4 (red): DOM side of t4-design.md decisions 1, 3, 5. Mock data only.
const BASE = cycleMock as unknown as CycleScreen;
const CAT_COLOURS = { Food: '#e8a87c' };
const NONE = 'var(--cat-none)';
const META = {
  months: ['2099-01'],
  open_month: '2099-01',
  categories: ['Food', 'Kids'],
  to_review_count: 0,
  today: '2099-01-10',
  category_colours: CAT_COLOURS,
};
const catOf = (el: Element | null | undefined): string =>
  el ? ((el as HTMLElement).style.getPropertyValue('--cat') || '(unset)') : '(missing element)';

const lineOf = (category: string, subs: string[]) => {
  const first = BASE.categories[0] as CycleScreen['categories'][number];
  const sub0 = first.subcategories[0] ?? ({ ...first, subcategory: 'x' } as unknown as CycleScreen['categories'][number]['subcategories'][number]);
  return { ...first, category, subcategories: subs.map((s) => ({ ...sub0, subcategory: s })) };
};
const DATA: CycleScreen = { ...BASE, categories: [lineOf('Food', ['Groceries', 'Market']), lineOf('Kids', [])] };

function setTheme(t: 'light' | 'dark') {
  localStorage.setItem('moneyflow-theme', t);
  document.documentElement.dataset.theme = t;
}
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal('fetch', () => Promise.resolve(new Response(JSON.stringify(META), { status: 200, headers: { 'content-type': 'application/json' } })));
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

const renderWithMeta = (ui: ReactElement) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(['meta'], META);
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
};

describe.each(['light', 'dark'] as const)('MF-29/T4 D1: StatCard DOM order, %s', (theme) => {
  it.each([false, true])('label comes first and the icon second in every card (mobile=%s)', (mobile) => {
    setTheme(theme);
    const { container } = render(<StatCards data={BASE} view="UAH" mobile={mobile} />);
    const tops = Array.from(container.querySelectorAll('.scard-top'));
    expect(tops).toHaveLength(4);
    for (const top of tops) {
      const lab = top.querySelector('.scard-lab');
      const icon = top.querySelector('svg');
      expect(lab, 'label').not.toBeNull();
      expect(icon, 'icon').not.toBeNull();
      expect(lab!.compareDocumentPosition(icon!) & Node.DOCUMENT_POSITION_FOLLOWING, 'icon follows label').toBeTruthy();
    }
  });
});

describe.each(['light', 'dark'] as const)('MF-29/T4 D2: sub row --cat, %s', (theme) => {
  // light fails today (the style is set in dark only); dark passes today and guards the dropped useTheme branch
  it('a sub row carries --cat in the parent colour in this theme', () => {
    setTheme(theme);
    renderWithMeta(<CategoriesPanel data={DATA} view="UAH" />);
    expect(catOf(screen.getByText('Groceries').closest('li'))).toBe('#e8a87c');
  });
});

describe.each(['light', 'dark'] as const)('MF-29/T4 D7: category group markup, %s', (theme) => {
  it('one li.cat-group per category directly under the list, each carrying --cat', () => {
    setTheme(theme);
    const { container } = renderWithMeta(<CategoriesPanel data={DATA} view="UAH" />);
    const groups = Array.from(container.querySelectorAll('ul.row-list > li.cat-group'));
    expect(groups).toHaveLength(2);
    expect(catOf(groups[0])).toBe('#e8a87c');
    expect(catOf(groups[1])).toBe(NONE);
  });

  it('a group holds its category row and a nested ul of sub rows; a category without subs has no sub li', () => {
    setTheme(theme);
    const { container } = renderWithMeta(<CategoriesPanel data={DATA} view="UAH" />);
    const [food, kids] = Array.from(container.querySelectorAll('li.cat-group')) as HTMLElement[];
    expect(food, 'Food group').toBeDefined();
    const subs = Array.from(food!.querySelectorAll(':scope > ul > li'));
    expect(subs.map((li) => li.textContent ?? '').map((t) => (t.includes('Groceries') ? 'Groceries' : t.includes('Market') ? 'Market' : t))).toEqual(['Groceries', 'Market']);
    expect(food!.querySelector(':scope > :not(ul)')?.textContent ?? '').toContain('Food');
    expect(kids!.querySelectorAll(':scope > ul > li')).toHaveLength(0);
  });

  it('sub rows carry no stripe of their own (no cat-stripe class, no .cat-group)', () => {
    setTheme(theme);
    const { container } = renderWithMeta(<CategoriesPanel data={DATA} view="UAH" />);
    const subs = Array.from(container.querySelectorAll('li.cat-group > ul > li'));
    expect(subs).toHaveLength(2);
    for (const li of subs) {
      expect(li.classList.contains('cat-stripe')).toBe(false);
      expect(li.classList.contains('cat-group')).toBe(false);
    }
  });

  it('every row in a group (category row and each sub row) keeps a bar followed by its chip', () => {
    setTheme(theme);
    const { container } = renderWithMeta(<CategoriesPanel data={DATA} view="UAH" />);
    const rows = Array.from(container.querySelectorAll('li.cat-group > :not(ul), li.cat-group > ul > li'));
    expect(rows).toHaveLength(4);
    for (const row of rows) {
      expect(row.querySelector(':scope > .bar'), 'bar').not.toBeNull();
      expect(row.querySelector(':scope > .cchip'), 'chip').not.toBeNull();
    }
  });
});

describe('MF-29/T4 D7: mobile rows stay flat', () => {
  it('the mobile list has no .cat-group (the 3px stripe sits on each row)', () => {
    setTheme('light');
    const { container } = renderWithMeta(<CategoriesPanel data={DATA} view="UAH" mobile />);
    expect(container.querySelectorAll('li.cat-stripe').length).toBeGreaterThan(0);
    expect(container.querySelector('.cat-group')).toBeNull();
  });
});
