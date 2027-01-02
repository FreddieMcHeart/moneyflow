import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../palette.fixture.json';
import type { CycleScreen } from '../api';
import cycleMock from '../mocks/cycle.json';
import { money } from '../format';
import { openCategories } from '../test/openCategories';
import { CategoriesPanel, chipOf, ComingUpPanel, DonutPanel, noSpendingYet } from './cyclePanels';

const line = (plan: string, spent: string, left: string, count: number) =>
  ({ plan, spent, left, state: 'ok', count }) as unknown as Parameters<typeof chipOf>[0];

describe('noSpendingYet', () => {
  it('is true for count 0 and plan > 0', () => {
    expect(noSpendingYet({ plan: '100.00', count: 0 })).toBe(true);
  });
  it('is false for plan 0', () => {
    expect(noSpendingYet({ plan: '0.00', count: 0 })).toBe(false);
  });
  it('is false for count 2 with net zero spent', () => {
    expect(noSpendingYet({ plan: '100.00', count: 2 })).toBe(false);
  });
  it('is false for count 1', () => {
    expect(noSpendingYet({ plan: '100.00', count: 1 })).toBe(false);
  });
});

describe('chipOf with noSpendingYet', () => {
  it('returns the no-spending chip for count 0 and plan > 0', () => {
    expect(chipOf(line('100.00', '0.00', '100.00', 0), 'UAH')).toEqual({ text: 'no spending yet', cls: ' chip-none' });
  });
  it('keeps the old chip for plan 0', () => {
    expect(chipOf(line('0.00', '0.00', '0.00', 0), 'UAH')).toEqual({ text: money('0.00', 'UAH') + ' left', cls: '' });
  });
  it('keeps the old chip for count 2 with net zero spent', () => {
    expect(chipOf(line('100.00', '0.00', '100.00', 2), 'UAH')).toEqual({ text: money('100.00', 'UAH') + ' left', cls: '' });
  });
  it('keeps the old chip for count 1', () => {
    expect(chipOf(line('100.00', '40.00', '60.00', 1), 'UAH')).toEqual({ text: money('60.00', 'UAH') + ' left', cls: '' });
  });
});

describe('chipOf paid within two hryvnias (MF-14)', () => {
  const paid = { text: 'paid', cls: ' chip-cat-paid' };
  it('exactly paid', () => {
    expect(chipOf(line('100.00', '100.00', '0.00', 1), 'UAH')).toEqual(paid);
  });
  it('just under 1.00', () => {
    expect(chipOf(line('100.00', '99.01', '0.99', 1), 'UAH')).toEqual(paid);
  });
  it('a few kopecks', () => {
    expect(chipOf(line('100.00', '99.95', '0.05', 1), 'UAH')).toEqual(paid);
  });
  it('exactly 1.00', () => {
    expect(chipOf(line('100.00', '99.00', '1.00', 1), 'UAH')).toEqual(paid);
  });
  it('just over 1.00', () => {
    expect(chipOf(line('100.00', '98.99', '1.01', 1), 'UAH')).toEqual(paid);
  });
  it('just under 2.00', () => {
    expect(chipOf(line('100.00', '98.01', '1.99', 1), 'UAH')).toEqual(paid);
  });
  it('exactly 2.00', () => {
    expect(chipOf(line('100.00', '98.00', '2.00', 1), 'UAH')).toEqual({ text: money('2.00', 'UAH') + ' left', cls: '' });
  });
  it('just over 2.00', () => {
    expect(chipOf(line('100.00', '97.99', '2.01', 1), 'UAH')).toEqual({ text: money('2.01', 'UAH') + ' left', cls: '' });
  });
  it('Credit category at 1.07', () => {
    expect(chipOf(line('5000.00', '4998.93', '1.07', 3), 'UAH')).toEqual(paid);
  });
  it('net-zero refunds', () => {
    expect(chipOf(line('0.50', '0.00', '0.50', 2), 'UAH')).toEqual({ text: money('0.50', 'UAH') + ' left', cls: '' });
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

beforeEach(() => {
  vi.stubGlobal('fetch', () =>
    Promise.resolve(new Response(JSON.stringify(META_C), { status: 200, headers: { 'content-type': 'application/json' } })),
  );
});
afterEach(() => vi.unstubAllGlobals());

const renderWithMeta = (ui: ReactElement) =>
  render(
    <QueryClientProvider client={metaClient()}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );

const BASE = cycleMock as unknown as CycleScreen;
const lineOf = (category: string, subs: string[]) => {
  const first = BASE.categories[0] as CycleScreen['categories'][number];
  const sub0 = first.subcategories[0] ?? ({ ...first, subcategory: 'x' } as unknown as CycleScreen['categories'][number]['subcategories'][number]);
  return {
    ...first,
    category,
    subcategories: subs.map((s) => ({ ...sub0, subcategory: s })),
  };
};
const COLOUR_DATA: CycleScreen = {
  ...BASE,
  categories: [lineOf('Food', ['Groceries']), lineOf('Kids', [])],
  coming_up: [
    { category: 'Food', subcategory: null, plan: '10.00', spent: '0.00', left: '10.00', due: '2099-01-12', days: 2 },
    { category: 'Kids', subcategory: null, plan: '20.00', spent: '0.00', left: '20.00', due: '2099-01-12', days: 2 },
  ],
  pie: [
    { label: 'Food', spent: '50.00', share_pct: 50 },
    { label: 'Kids', spent: '30.00', share_pct: 30 },
    { label: 'Other', spent: '20.00', share_pct: 20 },
  ],
};

describe('Variant B colours on This cycle (MF-15/T3)', () => {
  it('category group (li.cat-group) carries --cat with the category colour, Kids the fallback (MF-29/T4 D7)', () => {
    renderWithMeta(<CategoriesPanel data={COLOUR_DATA} view="UAH" />);
    const food = screen.getByText('Food').closest('.cat-group');
    const kids = screen.getByText('Kids').closest('.cat-group');
    expect(food?.tagName).toBe('LI');
    expect(pairOf(food)).toEqual([FOOD, FD.dBase]);
    expect(allVars(food)).toEqual(EXPECT_FOOD);
    expect(kids?.tagName).toBe('LI');
    expect(pairOf(kids)).toEqual([NONE, NONE]);
    expect(allVars(kids)).toEqual(EXPECT_NONE);
  });

  it('subcategory row has an aria-hidden cat-dot inside .cname in the parent colour', () => {
    renderWithMeta(<CategoriesPanel data={COLOUR_DATA} view="UAH" />);
    openCategories();
    const sub = screen.getByText('Groceries').closest('li');
    const dot = sub?.querySelector('.cname .cat-dot');
    expect(dot?.getAttribute('aria-hidden')).toBe('true');
    expect(pairOf(dot)).toEqual([FOOD, FD.dBase]);
    expect(allVars(dot)).toEqual(EXPECT_FOOD);
  });

  it('mobile plain row carries cat-stripe with the category colour, Kids the fallback', () => {
    renderWithMeta(<CategoriesPanel data={COLOUR_DATA} view="UAH" mobile />);
    const food = screen.getByText('Food').closest('li');
    const kids = screen.getByText('Kids').closest('li');
    expect(food?.classList.contains('cat-stripe')).toBe(true);
    expect(pairOf(food)).toEqual([FOOD, FD.dBase]);
    expect(allVars(food)).toEqual(EXPECT_FOOD);
    expect(pairOf(kids)).toEqual([NONE, NONE]);
    expect(allVars(kids)).toEqual(EXPECT_NONE);
  });

  it('donut slices carry the catVars properties, Other and an uncoloured name the fallback, and no inline stroke', () => {
    const { container } = renderWithMeta(<DonutPanel data={COLOUR_DATA} view="UAH" />);
    const els = Array.from(container.querySelectorAll('.donut-slice'));
    expect(els.map((p) => allVars(p))).toEqual([EXPECT_FOOD, EXPECT_NONE, EXPECT_NONE]);
    expect(els.map((p) => (p as SVGElement).style.stroke)).toEqual(['', '', '']);
  });

  it('legend swatches carry the catVars properties, Other and an uncoloured name the fallback, and no inline background', () => {
    const { container } = renderWithMeta(<DonutPanel data={COLOUR_DATA} view="UAH" />);
    const els = Array.from(container.querySelectorAll('.swatch'));
    expect(els.map((p) => allVars(p))).toEqual([EXPECT_FOOD, EXPECT_NONE, EXPECT_NONE]);
    expect(els.map((p) => (p as HTMLElement).style.background)).toEqual(['', '', '']);
  });

  it('the Other slice stays the fallback even when the meta has a colour named Other', () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(['meta'], { ...META_C, category_colours: { ...META_C.category_colours, Other: '#123456' } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <DonutPanel data={COLOUR_DATA} view="UAH" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const slices = Array.from(container.querySelectorAll('.donut-slice'));
    const swatches = Array.from(container.querySelectorAll('.swatch'));
    expect(allVars(slices[2])).toEqual(EXPECT_NONE);
    expect(allVars(swatches[2])).toEqual(EXPECT_NONE);
  });

  it('Coming up panel dots follow the category colour', () => {
    renderWithMeta(<ComingUpPanel data={COLOUR_DATA} view="UAH" />);
    const rows = screen.getAllByRole('listitem');
    expect(pairOf(rows[0]?.querySelector('.coming-name .cat-dot'))).toEqual([FOOD, FD.dBase]);
    expect(allVars(rows[0]?.querySelector('.coming-name .cat-dot'))).toEqual(EXPECT_FOOD);
    expect(pairOf(rows[1]?.querySelector('.coming-name .cat-dot'))).toEqual([NONE, NONE]);
    expect(allVars(rows[1]?.querySelector('.coming-name .cat-dot'))).toEqual(EXPECT_NONE);
  });
});

// --- MF-32/T2 (red): shades on bars, chips, dots and stripes. Mock data only. ---
// The element that sets --cat-l: the node itself or its nearest ancestor (the shades are inherited by bar and chip).
const scopeOf = (el: Element | null | undefined): Element | null => {
  let n: Element | null | undefined = el;
  while (n && !(n as HTMLElement).style.getPropertyValue('--cat-l')) n = n.parentElement;
  return n ?? null;
};
const overData = (plan: string, spent: string, left: string): CycleScreen => ({
  ...BASE,
  categories: [{ ...lineOf('Food', []), state: 'over', plan, spent, left } as CycleScreen['categories'][number]],
});

describe('MF-32/T2 This cycle shades', () => {
  it('desktop group carries all eight shades for Food, and only the two none vars for Kids', () => {
    renderWithMeta(<CategoriesPanel data={COLOUR_DATA} view="UAH" />);
    expect(allVars(screen.getByText('Food').closest('.cat-group'))).toEqual(EXPECT_FOOD);
    expect(allVars(screen.getByText('Kids').closest('.cat-group'))).toEqual(EXPECT_NONE);
  });

  it('the group bar and chip sit under an element that carries the Food shades', () => {
    const { container } = renderWithMeta(<CategoriesPanel data={COLOUR_DATA} view="UAH" />);
    const group = screen.getByText('Food').closest('.cat-group') as HTMLElement;
    expect(allVars(scopeOf(group.querySelector('.row.cat .bar i')))).toEqual(EXPECT_FOOD);
    expect(allVars(scopeOf(group.querySelector('.row.cat .chip-cat')))).toEqual(EXPECT_FOOD);
    expect(container.querySelector('.cat-group')).not.toBeNull();
  });

  it('a sub row carries the shades on its row, its dot, its bar and its chip', () => {
    renderWithMeta(<CategoriesPanel data={COLOUR_DATA} view="UAH" />);
    openCategories();
    const sub = screen.getByText('Groceries').closest('li') as HTMLElement;
    expect(allVars(sub)).toEqual(EXPECT_FOOD);
    expect(allVars(sub.querySelector('.cat-dot'))).toEqual(EXPECT_FOOD);
    expect(allVars(scopeOf(sub.querySelector('.bar i')))).toEqual(EXPECT_FOOD);
    expect(allVars(scopeOf(sub.querySelector('.chip-cat')))).toEqual(EXPECT_FOOD);
  });

  it('a mobile row carries the shades; its bar and chip inherit them; Kids has none', () => {
    renderWithMeta(<CategoriesPanel data={COLOUR_DATA} view="UAH" mobile />);
    const food = screen.getByText('Food').closest('li') as HTMLElement;
    const kids = screen.getByText('Kids').closest('li') as HTMLElement;
    expect(allVars(food)).toEqual(EXPECT_FOOD);
    expect(allVars(scopeOf(food.querySelector('.bar i')))).toEqual(EXPECT_FOOD);
    expect(allVars(scopeOf(food.querySelector('.chip-cat')))).toEqual(EXPECT_FOOD);
    expect(allVars(kids)).toEqual(EXPECT_NONE);
  });

  it('an over line: i.o is full width with --keep = plan / spent x 100', () => {
    const { container } = renderWithMeta(<CategoriesPanel data={overData('100.00', '140.00', '-40.00')} view="UAH" />);
    const o = container.querySelector('.bar i.o') as HTMLElement;
    expect(o).not.toBeNull();
    expect(o.style.width).toBe('100%');
    const keep = o.style.getPropertyValue('--keep');
    expect(keep).toMatch(/%$/);
    expect(parseFloat(keep)).toBeCloseTo(71.43, 1);
  });

  it('an over line with plan 0 gives --keep 0%', () => {
    const { container } = renderWithMeta(<CategoriesPanel data={overData('0.00', '30.00', '-30.00')} view="UAH" />);
    const o = container.querySelector('.bar i.o') as HTMLElement;
    expect(o.style.getPropertyValue('--keep')).toBe('0%');
    expect(o.style.width).toBe('100%');
  });

  it('an over line chip is a chip-cat-over that sits under the Food shades', () => {
    const { container } = renderWithMeta(<CategoriesPanel data={overData('100.00', '140.00', '-40.00')} view="UAH" />);
    expect(allVars(scopeOf(container.querySelector('.chip-cat-over')))).toEqual(EXPECT_FOOD);
  });

  it('under plan the bar has no --keep and keeps its percentage width', () => {
    const data = { ...BASE, categories: [{ ...lineOf('Food', []), state: 'ok', plan: '100.00', spent: '40.00', left: '60.00' } as CycleScreen['categories'][number]] };
    const { container } = renderWithMeta(<CategoriesPanel data={data} view="UAH" />);
    const i = container.querySelector('.bar i') as HTMLElement;
    expect(i.classList.contains('o')).toBe(false);
    expect(i.style.getPropertyValue('--keep')).toBe('');
    expect(i.style.width).toBe('40%');
  });

  it('Coming up panel dots carry the full shade set', () => {
    renderWithMeta(<ComingUpPanel data={COLOUR_DATA} view="UAH" />);
    const rows = screen.getAllByRole('listitem');
    expect(allVars(rows[0]?.querySelector('.coming-name .cat-dot'))).toEqual(EXPECT_FOOD);
  });
});
