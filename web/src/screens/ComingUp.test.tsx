import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../palette.fixture.json';
import type { ComingUp as ComingUpItem } from '../api';
import { approx, money } from '../format';
import { ComingUp } from './ComingUp';

function leafText(text: string) {
  // smallest element whose whole text is exactly `text`
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent?.trim() === text &&
    !Array.from(el.children).some((c) => c.textContent?.trim() === text);
}

const ITEMS: ComingUpItem[] = [
  { category: 'Housing', subcategory: null, plan: '500.00', spent: '100.00', left: '400.00' },
  { category: 'Fun', subcategory: 'Cinema', plan: '1234.50', spent: '0.00', left: '1234.50' },
  { category: 'Health', subcategory: null, plan: '80.00', spent: '10.00', left: '70.00' },
];

describe('ComingUp', () => {
  it('renders one list row per item with its name and formatted plan amount', () => {
    render(<QueryClientProvider client={new QueryClient()}><ComingUp items={ITEMS} view="UAH" /></QueryClientProvider>);
    const rows = screen.getAllByRole('listitem');
    expect(rows).toHaveLength(ITEMS.length);
    const names = ['Housing', 'Cinema', 'Health']; // subcategory when present, else category
    ITEMS.forEach((item, i) => {
      const row = rows[i] as HTMLElement;
      expect(within(row).getByText(names[i] as string)).toBeInTheDocument();
      expect(within(row).getByText(leafText(money(item.plan, 'UAH')))).toBeInTheDocument();
    });
  });

  it('formats in dollars in the USD view', () => {
    render(<QueryClientProvider client={new QueryClient()}><ComingUp items={ITEMS} view="USD" /></QueryClientProvider>);
    const first = screen.getAllByRole('listitem')[0] as HTMLElement;
    expect(within(first).getByText(leafText(money('500.00', 'USD')))).toBeInTheDocument();
  });

  it('puts a leading ≈ on every plan figure in ALL and not in UAH', () => {
    const { unmount } = render(<QueryClientProvider client={new QueryClient()}><ComingUp items={ITEMS} view="ALL" /></QueryClientProvider>);
    for (const item of ITEMS) {
      expect(screen.getByText(leafText(approx(money(item.plan, 'ALL'))))).toBeInTheDocument();
    }
    unmount();
    render(<QueryClientProvider client={new QueryClient()}><ComingUp items={ITEMS} view="UAH" /></QueryClientProvider>);
    expect(screen.getAllByRole('listitem')).toHaveLength(ITEMS.length); // positive control
    expect(document.body.textContent).not.toContain('≈');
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

beforeEach(() => {
  vi.stubGlobal('fetch', () =>
    Promise.resolve(new Response(JSON.stringify(META_C), { status: 200, headers: { 'content-type': 'application/json' } })),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe('ComingUp category dots (MF-15/T3)', () => {
  it('puts a cat-dot inside .coming-name: Food in its colour, Kids in the fallback', () => {
    const items: ComingUpItem[] = [
      { category: 'Food', subcategory: null, plan: '10.00', spent: '0.00', left: '10.00' },
      { category: 'Kids', subcategory: null, plan: '20.00', spent: '0.00', left: '20.00' },
    ];
    render(
      <QueryClientProvider client={metaClient()}>
        <ComingUp items={items} view="UAH" />
      </QueryClientProvider>,
    );
    const rows = screen.getAllByRole('listitem');
    expect(pairOf(rows[0]?.querySelector('.coming-name .cat-dot'))).toEqual([FOOD, FD.dBase]);
    expect(allVars(rows[0]?.querySelector('.coming-name .cat-dot'))).toEqual(EXPECT_FOOD);
    expect(pairOf(rows[1]?.querySelector('.coming-name .cat-dot'))).toEqual([NONE, NONE]);
    expect(allVars(rows[1]?.querySelector('.coming-name .cat-dot'))).toEqual(EXPECT_NONE);
  });

  it('uses the parent category colour for a subcategory item', () => {
    const items: ComingUpItem[] = [
      { category: 'Food', subcategory: 'Groceries', plan: '10.00', spent: '0.00', left: '10.00' },
    ];
    render(
      <QueryClientProvider client={metaClient()}>
        <ComingUp items={items} view="UAH" />
      </QueryClientProvider>,
    );
    expect(pairOf(screen.getByRole('listitem').querySelector('.coming-name .cat-dot'))).toEqual([FOOD, FD.dBase]);
    expect(allVars(screen.getByRole('listitem').querySelector('.coming-name .cat-dot'))).toEqual(EXPECT_FOOD);
  });
});
