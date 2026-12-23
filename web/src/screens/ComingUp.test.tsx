import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from '../palette.fixture.json';
import type { ComingUp as ComingUpItem, CycleScreen } from '../api';
import { approx, money, type View } from '../format';
import cycleMock from '../mocks/cycle.json';
import { ComingUp } from './ComingUp';
import { ComingUpPanel } from './cyclePanels';

function leafText(text: string) {
  // smallest element whose whole text is exactly `text`
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent?.trim() === text &&
    !Array.from(el.children).some((c) => c.textContent?.trim() === text);
}

const ITEMS: ComingUpItem[] = [
  { category: 'Housing', subcategory: null, plan: '500.00', spent: '100.00', left: '400.00', due: '2099-01-05', days: -5 },
  { category: 'Fun', subcategory: 'Cinema', plan: '1234.50', spent: '0.00', left: '1234.50', due: '2099-01-10', days: 0 },
  { category: 'Health', subcategory: null, plan: '80.00', spent: '10.00', left: '70.00', due: '2099-01-15', days: 5 },
];

const BASE = cycleMock as unknown as CycleScreen;
const screenOf = (coming_up: ComingUpItem[], over: Partial<CycleScreen> = {}): CycleScreen => ({
  ...BASE,
  coming_up,
  due_left: '675.00',
  due_set: true,
  bank_to: '2099-01-09',
  ...over,
});
const closed = { headline: { ...BASE.headline, open: false } };
const inRouter = (ui: React.ReactElement) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
const show = (data: CycleScreen, view: View) => inRouter(<ComingUp data={data} view={view} />);

describe('ComingUp', () => {
  it('renders one list row per item with its name and formatted amount left', () => {
    render(<QueryClientProvider client={new QueryClient()}><ComingUp data={screenOf(ITEMS)} view="UAH" /></QueryClientProvider>);
    const rows = screen.getAllByRole('listitem');
    expect(rows).toHaveLength(ITEMS.length);
    const names = ['Housing', 'Cinema', 'Health']; // subcategory when present, else category
    ITEMS.forEach((item, i) => {
      const row = rows[i] as HTMLElement;
      expect(within(row).getByText(names[i] as string)).toBeInTheDocument();
      expect(within(row).getByText(leafText(money(item.left, 'UAH')))).toBeInTheDocument();
    });
  });

  it('formats in dollars in the USD view', () => {
    render(<QueryClientProvider client={new QueryClient()}><ComingUp data={screenOf(ITEMS)} view="USD" /></QueryClientProvider>);
    const first = screen.getAllByRole('listitem')[0] as HTMLElement;
    expect(within(first).getByText(leafText(money('400.00', 'USD')))).toBeInTheDocument();
  });

  it('puts a leading ≈ on every amount left in ALL and not in UAH', () => {
    const { unmount } = render(<QueryClientProvider client={new QueryClient()}><ComingUp data={screenOf(ITEMS)} view="ALL" /></QueryClientProvider>);
    for (const item of ITEMS) {
      expect(screen.getByText(leafText(approx(money(item.left, 'ALL'))))).toBeInTheDocument();
    }
    unmount();
    render(<QueryClientProvider client={new QueryClient()}><ComingUp data={screenOf(ITEMS)} view="UAH" /></QueryClientProvider>);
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

describe('ComingUp category dots (MF-15/T3)', () => {
  it('puts a cat-dot inside .coming-name: Food in its colour, Kids in the fallback', () => {
    const items: ComingUpItem[] = [
      { category: 'Food', subcategory: null, plan: '10.00', spent: '0.00', left: '10.00', due: '2099-01-12', days: 2 },
      { category: 'Kids', subcategory: null, plan: '20.00', spent: '0.00', left: '20.00', due: '2099-01-12', days: 2 },
    ];
    render(
      <QueryClientProvider client={metaClient()}>
        <ComingUp data={screenOf(items)} view="UAH" />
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
      { category: 'Food', subcategory: 'Groceries', plan: '10.00', spent: '0.00', left: '10.00', due: '2099-01-12', days: 2 },
    ];
    render(
      <QueryClientProvider client={metaClient()}>
        <ComingUp data={screenOf(items)} view="UAH" />
      </QueryClientProvider>,
    );
    expect(pairOf(screen.getByRole('listitem').querySelector('.coming-name .cat-dot'))).toEqual([FOOD, FD.dBase]);
    expect(allVars(screen.getByRole('listitem').querySelector('.coming-name .cat-dot'))).toEqual(EXPECT_FOOD);
  });
});

// --- MF-42/T3: by due date ---
const item = (over: Partial<ComingUpItem> = {}): ComingUpItem => ({
  category: 'Food',
  subcategory: 'Groceries',
  plan: '500.00',
  spent: '100.00',
  left: '400.00',
  due: '2099-01-05',
  days: 5,
  ...over,
});
const rowsOf = (el: HTMLElement): HTMLElement[] => Array.from(el.querySelectorAll<HTMLElement>('.coming-row'));
const leaves = (el: HTMLElement | undefined): string[] =>
  Array.from(el?.querySelectorAll('*') ?? [])
    .filter((e) => e.children.length === 0)
    .map((e) => e.textContent?.trim() ?? '');
const chipIn = (row: HTMLElement | undefined): HTMLElement => {
  const chip = row?.querySelector<HTMLElement>('.chip');
  expect(chip, 'no .chip in the row').toBeTruthy();
  return chip as HTMLElement;
};
const NOTE = 'Bank data up to 9 Jan. A payment made later is not here yet.';
const EMPTY = {
  closed: 'This cycle is closed.',
  notStarted: 'This cycle has not started yet.',
  noDays: 'No payment has a due day yet.',
  currency: 'Nothing to pay in this currency.',
  done: 'Every payment with a due day is made or closed.',
};
function expectOnly(el: HTMLElement, wanted: keyof typeof EMPTY) {
  expect(el.textContent).toContain(EMPTY[wanted]);
  for (const [key, text] of Object.entries(EMPTY)) {
    if (key !== wanted) expect(el.textContent).not.toContain(text);
  }
  if (wanted !== 'noDays') expect(screen.queryByRole('link', { name: 'Set due days on Plan' })).toBeNull();
}

describe('ComingUp rows by due date (MF-42/T3)', () => {
  it('shows the short date, category dot, name, chip and amount left', () => {
    const { container } = show(screenOf([item()]), 'UAH');
    const row = rowsOf(container)[0];
    expect(leaves(row)).toContain('5 Jan');
    expect(row?.querySelector('.cat-dot')).toBeTruthy();
    expect(leaves(row)).toContain('Groceries');
    expect(chipIn(row).textContent).toBe('in 5 days');
    expect(row?.querySelector('.num')?.textContent).toBe(money('400.00', 'UAH'));
  });

  it.each([
    [-5, '5 days late', 'chip-over'],
    [-1, '1 day late', 'chip-over'],
    [0, 'today', 'chip-ok'],
    [1, 'in 1 day', null],
    [5, 'in 5 days', null],
  ])('days %i shows the chip "%s"', (days, text, tone) => {
    const { container } = show(screenOf([item({ days })]), 'UAH');
    const chip = chipIn(rowsOf(container)[0]);
    expect(chip.textContent).toBe(text);
    expect(chip.classList.contains('chip-over')).toBe(tone === 'chip-over');
    expect(chip.classList.contains('chip-ok')).toBe(tone === 'chip-ok');
  });

  it('takes the chip from days, not from due and the browser clock', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2099-02-20T12:00:00Z'));
    try {
      const { container } = show(screenOf([item({ due: '2099-01-05', days: 3 })]), 'UAH');
      expect(chipIn(rowsOf(container)[0]).textContent).toBe('in 3 days');
    } finally {
      vi.useRealTimers();
    }
  });

  it('keeps the order the server sent', () => {
    // deliberately neither date nor name order
    const items = [
      item({ subcategory: 'Water', due: '2099-01-20', days: 10 }),
      item({ subcategory: 'Gas', due: '2099-01-05', days: -5 }),
      item({ subcategory: 'Power', due: '2099-01-12', days: 2 }),
    ];
    const { container } = show(screenOf(items), 'UAH');
    const got = rowsOf(container).map((row) => leaves(row).filter((s) => /^(\d+ Jan|Water|Gas|Power)$/.test(s)));
    expect(got).toEqual([
      ['20 Jan', 'Water'],
      ['5 Jan', 'Gas'],
      ['12 Jan', 'Power'],
    ]);
  });
});

describe('Coming up of a cycle that has not started', () => {
  it('says so instead of calling it closed', () => {
    const base = screenOf([]);
    const headline = { ...base.headline, open: false, day: null, days_total: null, days_left: null };
    const { container } = show({ ...base, headline }, 'ALL');
    expectOnly(container, 'notStarted');
  });
});

describe('Coming up head (MF-42/T3)', () => {
  it.each([
    ['ALL', approx(money('675.00', 'ALL')) + ' to pay'],
    ['UAH', money('675.00', 'UAH') + ' to pay'],
    ['USD', money('675.00', 'USD') + ' to pay'],
  ] as const)('in the %s view shows the count and due_left on the right', (view, sum) => {
    const { container } = inRouter(<ComingUpPanel data={screenOf(ITEMS)} view={view} />);
    expect(container.querySelector('.ph .cnt')?.textContent).toBe('3');
    expect(container.querySelector('.ph .va')?.textContent).toBe(sum);
  });

  it('shows neither count nor sum for an empty list', () => {
    const { container } = inRouter(<ComingUpPanel data={screenOf([], { due_left: '0.00' })} view="ALL" />);
    expect(container.querySelector('.ph h2')?.textContent).toBe('Coming up');
    expect(container.querySelector('.ph .cnt')).toBeNull();
    expect(container.querySelector('.ph .va')).toBeNull();
  });
});

describe('Coming up bank note (MF-42/T3)', () => {
  const late = screenOf([item({ days: -1 }), item({ subcategory: 'Market', days: 3 })]);

  it('shows the note when a row is late', () => {
    const { container } = show(late, 'UAH');
    expect(container.textContent).toContain(NOTE);
  });

  it('shows it for a late row but not for a row due today', () => {
    const first = show(late, 'UAH');
    expect(first.container.textContent).toContain(NOTE);
    first.unmount();
    const { container } = show(screenOf([item({ days: 0 })]), 'UAH');
    expect(container.textContent).not.toContain('Bank data');
  });

  it('shows it with bank_to but not when bank_to is null', () => {
    const first = show(late, 'UAH');
    expect(first.container.textContent).toContain(NOTE);
    first.unmount();
    const { container } = show({ ...late, bank_to: null }, 'UAH');
    expect(container.textContent).not.toContain('Bank data');
  });
});

describe('Coming up empty states, first match wins (MF-42/T3)', () => {
  it('closed cycle', () => {
    expectOnly(show(screenOf([], closed), 'ALL').container, 'closed');
  });

  it('closed cycle wins over due_set false', () => {
    expectOnly(show(screenOf([], { ...closed, due_set: false }), 'ALL').container, 'closed');
  });

  it('closed cycle wins over the currency view', () => {
    expectOnly(show(screenOf([], closed), 'UAH').container, 'closed');
  });

  it('no due day set: text and a link to Plan', () => {
    expectOnly(show(screenOf([], { due_set: false }), 'ALL').container, 'noDays');
    expect(screen.getByRole('link', { name: 'Set due days on Plan' })).toHaveAttribute('href', '/plan');
  });

  it('no due day set wins over the currency view', () => {
    expectOnly(show(screenOf([], { due_set: false }), 'UAH').container, 'noDays');
    expect(screen.getByRole('link', { name: 'Set due days on Plan' })).toHaveAttribute('href', '/plan');
  });

  it.each(['UAH', 'USD'] as const)('nothing in the %s view', (view) => {
    expectOnly(show(screenOf([]), view).container, 'currency');
  });

  it('otherwise every payment is made or closed', () => {
    expectOnly(show(screenOf([]), 'ALL').container, 'done');
  });
});
