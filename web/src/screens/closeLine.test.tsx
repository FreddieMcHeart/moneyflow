import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import type { CategoryLine, CycleScreen, PlanClosed, SubLine } from '../api';
import { money } from '../format';
import cycleMock from '../mocks/cycle.json';
import metaMock from '../mocks/meta.json';
import { CategoriesPanel } from './cyclePanels';
import { ThisCycleScreen } from './ThisCycle';

// MF-42/T5: Close and Undo on This cycle (spec section 6a, "Screen (T5)").

const BASE = cycleMock as unknown as CycleScreen;
const TOKEN_KEY = 'mf-write-token';
const MONTH = '2099-01';

const sub = (subcategory: string | null, over: Partial<SubLine> = {}): SubLine => ({
  subcategory,
  plan: '200.00',
  spent: '150.00',
  left: '50.00',
  state: 'ok',
  count: 3,
  closed: false,
  ...over,
});
const cat = (category: string, subcategories: SubLine[], over: Partial<CategoryLine> = {}): CategoryLine => ({
  category,
  plan: '900.00',
  spent: '300.00',
  left: '600.00',
  state: 'ok',
  count: 4,
  subcategories,
  ...over,
});

// One line of each kind: open, paid, over, without a plan, closed, closed and over, and one without a subcategory.
const LINES: SubLine[] = [
  sub('Groceries'),
  sub('Bakery', { spent: '200.00', left: '0.00' }),
  sub('Market', { spent: '280.00', left: '-80.00', state: 'over' }),
  sub('Snacks', { plan: '0.00', spent: '30.00', left: '-30.00', state: 'unplanned' }),
  sub('Coffee', { spent: '50.00', left: '0.00', closed: true }),
  sub('Treats', { spent: '260.00', left: '-60.00', state: 'over', closed: true }),
  sub(null, { spent: '0.00', left: '200.00', count: 0 }),
];

const comingUp = (category: string, subcategory: string | null) => ({
  category,
  subcategory,
  plan: '500.00',
  spent: '100.00',
  left: '400.00',
  due: '2099-01-12',
  days: 2,
});

function cycle(open = true): CycleScreen {
  return {
    ...BASE,
    headline: { ...BASE.headline, month: MONTH, open, days_left: open ? 11 : null },
    categories: [
      cat('Food', structuredClone(LINES)),
      cat('Rent', [], { plan: '500.00', spent: '100.00', left: '400.00' }),
      ...['Transport', 'Health', 'Fun', 'Kids', 'Savings', 'Pets'].map((n) => cat(n, [])),
    ],
    coming_up: open ? [comingUp('Rent', null), comingUp('Food', 'Groceries')] : [],
    due_left: open ? '800.00' : '0.00',
    due_set: true,
    to_review: [],
  };
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

type Write = { url: string; method: string; headers: Record<string, string>; body: PlanClosed };

// A server that remembers the marks: a write changes what the next GET /api/cycle answers.
function stubServer(opts: { data?: CycleScreen; refuse?: () => Response | null } = {}) {
  const state = structuredClone(opts.data ?? cycle());
  const writes: Write[] = [];
  const reads = { cycle: 0 };
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
    if (url.startsWith('/api/cycle')) {
      reads.cycle += 1;
      return Promise.resolve(json(state));
    }
    if (url === '/api/plan/closed') {
      const body = JSON.parse(String(init?.body)) as PlanClosed;
      writes.push({ url, method, headers: (init?.headers ?? {}) as Record<string, string>, body });
      const refusal = opts.refuse?.();
      if (refusal) return Promise.resolve(refusal);
      const line = state.categories
        .find((c) => c.category === body.category)
        ?.subcategories.find((s) => (s.subcategory ?? '') === body.subcategory);
      if (line) {
        // as the API does (spec 6a, Numbers): a closed line has no rest
        const rest = Number(line.plan) - Number(line.spent);
        line.closed = body.closed;
        line.left = (body.closed ? Math.min(rest, 0) : rest).toFixed(2);
      }
      const same = (i: { category: string; subcategory: string | null }) =>
        i.category === body.category && (i.subcategory ?? '') === body.subcategory;
      if (body.closed) state.coming_up = state.coming_up.filter((i) => !same(i));
      else if (!state.coming_up.some(same)) state.coming_up.push(comingUp(body.category, body.subcategory || null));
      return Promise.resolve(json({ updated: 1 }));
    }
    return Promise.reject(new Error('unexpected url ' + url));
  });
  return { writes, reads };
}

function media(phone: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: phone && query.includes('max-width: 639px'),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }));
}

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

async function show({ phone = false, month }: { phone?: boolean; month?: string } = {}) {
  media(phone);
  render(
    <QueryClientProvider client={client()}>
      <MemoryRouter initialEntries={[month ? '/?month=' + month : '/']}>
        <ThisCycleScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole('heading', { name: 'Plan vs actual' });
}

const panel = (title: string) => screen.getByRole('heading', { name: title }).closest('section') as HTMLElement;
const planPanel = () => panel('Plan vs actual');
const comingPanel = () => panel('Coming up');
const comingRows = () => Array.from(comingPanel().querySelectorAll<HTMLElement>('.coming-row'));
const comingNames = () => comingRows().map((r) => r.querySelector('.coming-name')?.textContent);
const lineRow = (name: string) => within(planPanel()).getByText(name, { selector: 'span' }).closest('li') as HTMLElement;
const lineNames = () =>
  ['Groceries', 'Bakery', 'Market', 'Snacks', 'Coffee', 'Treats', 'Other'].filter((n) =>
    within(planPanel()).queryByText(n, { selector: 'span' }),
  );
const chipText = (row: HTMLElement) => row.querySelector('.chip-cat, .chip')?.textContent;
const closeIn = (el: HTMLElement) => within(el).queryByRole('button', { name: /^Close\b/ });
const undoIn = (el: HTMLElement) => within(el).queryByRole('button', { name: /^Undo\b/ });
const click = (el: HTMLElement) => userEvent.click(el);

// The toast is a role=status element; other status elements may be on the page.
const statusTexts = () => screen.queryAllByRole('status').map((e) => e.textContent ?? '');
async function toast(pattern: RegExp): Promise<HTMLElement> {
  await waitFor(() => expect(statusTexts().join(' | ')).toMatch(pattern));
  return screen.getAllByRole('status').find((e) => pattern.test(e.textContent ?? '')) as HTMLElement;
}
const FAILED = /fail|could ?n.t|not /i;

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem(TOKEN_KEY, 'tok-1');
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('Coming up: the tick button (MF-42/T5)', () => {
  it('ends each row with a button named after its line', async () => {
    stubServer();
    await show();
    const rows = comingRows();
    expect(within(rows[0] as HTMLElement).queryByRole('button', { name: 'Close Rent' })).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).queryByRole('button', { name: 'Close Groceries' })).toBeInTheDocument();
  });

  it('a click sends closed true for the open month, an empty string for no subcategory, with the token', async () => {
    const { writes } = stubServer();
    await show();
    await click(within(comingPanel()).getByRole('button', { name: 'Close Rent' }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0]?.method).toBe('PUT');
    expect(writes[0]?.headers.authorization).toBe('Bearer tok-1');
    expect(writes[0]?.body).toEqual({ month: MONTH, category: 'Rent', subcategory: '', closed: true });
  });

  it('a click on a subcategory row sends its subcategory', async () => {
    const { writes } = stubServer();
    await show();
    await click(within(comingPanel()).getByRole('button', { name: 'Close Groceries' }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0]?.body).toEqual({ month: MONTH, category: 'Food', subcategory: 'Groceries', closed: true });
  });

  it('loads the cycle again, the row leaves and the toast says it is closed, with Undo', async () => {
    const { reads } = stubServer();
    await show();
    const before = reads.cycle;
    await click(within(comingPanel()).getByRole('button', { name: 'Close Rent' }));
    const box = await toast(/Rent is closed/);
    expect(within(box).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    await waitFor(() => expect(comingNames()).toEqual(['Groceries']));
    expect(reads.cycle).toBeGreaterThan(before);
  });

  it('Undo in the toast sends closed false and the row comes back', async () => {
    const { writes } = stubServer();
    await show();
    await click(within(comingPanel()).getByRole('button', { name: 'Close Rent' }));
    const box = await toast(/Rent is closed/);
    await waitFor(() => expect(comingNames()).toEqual(['Groceries']));
    await click(within(box).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[1]?.body).toEqual({ month: MONTH, category: 'Rent', subcategory: '', closed: false });
    expect(writes[1]?.headers.authorization).toBe('Bearer tok-1');
    await waitFor(() => expect(comingNames()).toContain('Rent'));
  });

  it('a failed write leaves the row and the toast says so', async () => {
    const { writes } = stubServer({ refuse: () => json({ detail: 'no open month' }, 409) });
    await show();
    await click(within(comingPanel()).getByRole('button', { name: 'Close Rent' }));
    await toast(FAILED);
    expect(writes).toHaveLength(1);
    expect(statusTexts().join(' ')).not.toMatch(/is closed/);
    expect(comingNames()).toEqual(['Rent', 'Groceries']);
  });

  it('without a token a click writes nothing and asks for it; with the token kept the write goes out', async () => {
    localStorage.clear();
    const { writes } = stubServer();
    await show();
    await click(within(comingPanel()).getByRole('button', { name: 'Close Rent' }));
    const field = await screen.findByLabelText('Write token');
    expect(writes).toHaveLength(0);
    expect(comingNames()).toContain('Rent');
    await userEvent.type(field, 'tok-new');
    await click(screen.getByRole('button', { name: 'Keep token' }));
    expect(localStorage.getItem(TOKEN_KEY)).toBe('tok-new');
    // the spec does not say whether keeping the token sends the pending close; click again only if it did not
    if (writes.length === 0) await click(within(comingPanel()).getByRole('button', { name: 'Close Rent' }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0]?.headers.authorization).toBe('Bearer tok-new');
  });

  it('a 401 drops the stored token and asks for it again', async () => {
    stubServer({ refuse: () => json({ detail: 'bad token' }, 401) });
    await show();
    await click(within(comingPanel()).getByRole('button', { name: 'Close Rent' }));
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
    expect(comingNames()).toContain('Rent');
  });

  it('a past cycle has no close buttons, even if the server still lists a row', async () => {
    const past = { ...cycle(false), coming_up: [comingUp('Rent', null)] };
    stubServer({ data: past });
    await show({ month: MONTH });
    expect(closeIn(comingPanel())).toBeNull();
  });
});

describe('Plan vs actual: a subcategory row (MF-42/T5)', () => {
  it('an open line has a Close button', async () => {
    stubServer();
    await show();
    expect(closeIn(lineRow('Groceries'))).toBeInTheDocument();
    expect(closeIn(lineRow('Other'))).toBeInTheDocument(); // nothing spent yet, still open
  });

  it.each([
    ['paid', 'Bakery'],
    ['over', 'Market'],
    ['without a plan', 'Snacks'],
  ])('a line that is %s has no Close button', async (_kind, name) => {
    stubServer();
    await show();
    expect(closeIn(lineRow('Groceries'))).toBeInTheDocument(); // positive control
    expect(closeIn(lineRow(name))).toBeNull();
    expect(undoIn(lineRow(name))).toBeNull();
  });

  it('a past cycle has no Close button on an open line', async () => {
    stubServer({ data: cycle(false) });
    await show({ month: MONTH });
    expect(closeIn(planPanel())).toBeNull();
  });

  it('a click on Close sends closed true and the line reads closed after the reload', async () => {
    const { writes } = stubServer();
    await show();
    await click(within(lineRow('Groceries')).getByRole('button', { name: /^Close\b/ }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0]?.body).toEqual({ month: MONTH, category: 'Food', subcategory: 'Groceries', closed: true });
    await waitFor(() => expect(chipText(lineRow('Groceries'))).toBe('closed'));
    expect(undoIn(lineRow('Groceries'))).toBeInTheDocument();
  });

  it('Close on the line without a subcategory sends an empty string', async () => {
    const { writes } = stubServer();
    await show();
    await click(within(lineRow('Other')).getByRole('button', { name: /^Close\b/ }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0]?.body).toEqual({ month: MONTH, category: 'Food', subcategory: '', closed: true });
  });

  it('a closed line stays in its place with the chip closed, Undo and no left text', async () => {
    stubServer();
    await show();
    expect(lineNames()).toEqual(['Groceries', 'Bakery', 'Market', 'Snacks', 'Coffee', 'Treats', 'Other']);
    const rows = Array.from(planPanel().querySelectorAll('li.sub'));
    expect(rows.indexOf(lineRow('Coffee'))).toBe(4);
    const row = lineRow('Coffee');
    expect(chipText(row)).toBe('closed');
    expect(row.textContent).not.toMatch(/left/);
    expect(undoIn(row)).toBeInTheDocument();
    expect(closeIn(row)).toBeNull();
  });

  it('a closed line over its plan shows over and keeps Undo', async () => {
    stubServer();
    await show();
    const row = lineRow('Treats');
    expect(chipText(row)).toBe('over ' + money('60.00', 'ALL'));
    expect(undoIn(row)).toBeInTheDocument();
    expect(closeIn(row)).toBeNull();
  });

  it('Undo on a closed line sends closed false and the line is open again', async () => {
    const { writes, reads } = stubServer();
    await show();
    const before = reads.cycle;
    await click(within(lineRow('Coffee')).getByRole('button', { name: /^Undo\b/ }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0]?.body).toEqual({ month: MONTH, category: 'Food', subcategory: 'Coffee', closed: false });
    await waitFor(() => expect(chipText(lineRow('Coffee'))).toBe(money('150.00', 'ALL') + ' left'));
    expect(closeIn(lineRow('Coffee'))).toBeInTheDocument();
    expect(undoIn(lineRow('Coffee'))).toBeNull();
    expect(reads.cycle).toBeGreaterThan(before);
  });

  it('a failed Close leaves the line open and the toast says so', async () => {
    stubServer({ refuse: () => json({ detail: 'no open month' }, 409) });
    await show();
    await click(within(lineRow('Groceries')).getByRole('button', { name: /^Close\b/ }));
    await toast(FAILED);
    expect(chipText(lineRow('Groceries'))).toBe(money('50.00', 'ALL') + ' left');
    expect(closeIn(lineRow('Groceries'))).toBeInTheDocument();
  });

  it('a failed Undo leaves the line closed and the toast says so', async () => {
    stubServer({ refuse: () => json({ detail: 'no open month' }, 409) });
    await show();
    await click(within(lineRow('Coffee')).getByRole('button', { name: /^Undo\b/ }));
    await toast(FAILED);
    expect(chipText(lineRow('Coffee'))).toBe('closed');
    expect(undoIn(lineRow('Coffee'))).toBeInTheDocument();
  });

  it('without a token Close writes nothing and asks for it', async () => {
    localStorage.clear();
    const { writes } = stubServer();
    await show();
    await click(within(lineRow('Groceries')).getByRole('button', { name: /^Close\b/ }));
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
    expect(writes).toHaveLength(0);
  });

  it('a past cycle shows the chip closed and no button', async () => {
    stubServer({ data: cycle(false) });
    await show({ month: MONTH });
    expect(chipText(lineRow('Coffee'))).toBe('closed');
    expect(within(planPanel()).queryAllByRole('button')).toHaveLength(0);
  });
});

describe('the category chip (MF-42/T5)', () => {
  function categoryChip(plan: string, spent: string, left: string, count = 2) {
    media(false);
    const data = { ...cycle(), categories: [cat('Food', [], { plan, spent, left, count })] };
    const { container } = render(
      <QueryClientProvider client={client()}>
        <MemoryRouter>
          <CategoriesPanel data={data} view="UAH" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    return container.querySelector('.chip-cat')?.textContent;
  }
  beforeEach(() => {
    stubServer();
  });

  // left around 2, plan - spent far above it
  it('left just under 2 reads closed', () => {
    expect(categoryChip('100.00', '50.00', '1.99')).toBe('closed');
  });
  it.each(['2.00', '2.01'])('left %s reads as money left', (left) => {
    expect(categoryChip('100.00', '50.00', left)).toBe(money(left, 'UAH') + ' left');
  });

  // plan - spent around 2, left 0
  it('plan - spent just under 2 is really paid', () => {
    expect(categoryChip('100.00', '98.01', '0.00')).toBe('paid');
  });
  it.each(['98.00', '97.99'])('spent %s of 100 with nothing left reads closed', (spent) => {
    expect(categoryChip('100.00', spent, '0.00')).toBe('closed');
  });

  it('a category paid in full still reads paid', () => {
    expect(categoryChip('100.00', '100.00', '0.00')).toBe('paid');
  });

  it('a category with nothing spent and every line closed reads closed', () => {
    expect(categoryChip('100.00', '0.00', '0.00', 0)).toBe('closed');
  });
});

describe('phone: a category opens its lines (MF-42/T5)', () => {
  const opener = (name: string) =>
    within(planPanel())
      .queryAllByRole('button', { name: new RegExp(name) })
      .find((b) => b.hasAttribute('aria-expanded'));
  async function openFood() {
    const button = opener('Food');
    expect(button, 'no button with aria-expanded for Food').toBeTruthy();
    await click(button as HTMLElement);
  }

  it('a tap opens the lines with Close or Undo, a second tap closes them', async () => {
    stubServer();
    await show({ phone: true });
    expect(lineNames()).toEqual([]);
    expect(opener('Food'), 'no button with aria-expanded for Food').toBeTruthy();
    expect(opener('Food')).toHaveAttribute('aria-expanded', 'false');
    await openFood();
    expect(opener('Food')).toHaveAttribute('aria-expanded', 'true');
    expect(lineNames()).toEqual(['Groceries', 'Bakery', 'Market', 'Snacks', 'Coffee', 'Treats', 'Other']);
    expect(closeIn(lineRow('Groceries'))).toBeInTheDocument();
    expect(closeIn(lineRow('Bakery'))).toBeNull();
    expect(undoIn(lineRow('Coffee'))).toBeInTheDocument();
    expect(chipText(lineRow('Coffee'))).toBe('closed');
    await openFood();
    expect(opener('Food')).toHaveAttribute('aria-expanded', 'false');
    expect(lineNames()).toEqual([]);
  });

  it('Close on an opened line sends closed true and the line reads closed', async () => {
    const { writes } = stubServer();
    await show({ phone: true });
    await openFood();
    await click(within(lineRow('Groceries')).getByRole('button', { name: /^Close\b/ }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0]?.body).toEqual({ month: MONTH, category: 'Food', subcategory: 'Groceries', closed: true });
    await waitFor(() => expect(chipText(lineRow('Groceries'))).toBe('closed'));
  });

  it('a past cycle opens the lines with the chip and no button on them', async () => {
    stubServer({ data: cycle(false) });
    await show({ phone: true, month: MONTH });
    await openFood();
    expect(chipText(lineRow('Coffee'))).toBe('closed');
    expect(closeIn(planPanel())).toBeNull();
    expect(undoIn(planPanel())).toBeNull();
  });

  it('a category with a closed rest reads closed on the phone row', async () => {
    const data = cycle();
    data.categories[0] = cat('Food', [], { plan: '100.00', spent: '50.00', left: '0.00' });
    stubServer({ data });
    await show({ phone: true });
    expect(planPanel().querySelector('.chip-cat')?.textContent).toBe('closed');
  });

  it('"N more categories" is a button that shows the rest', async () => {
    stubServer();
    await show({ phone: true });
    expect(within(planPanel()).queryByText('Pets')).toBeNull();
    const more = within(planPanel()).queryByRole('button', { name: /2 more categories/ });
    expect(more).toBeInTheDocument();
    await click(more as HTMLElement);
    expect(within(planPanel()).getByText('Savings')).toBeInTheDocument();
    expect(within(planPanel()).getByText('Pets')).toBeInTheDocument();
  });
});

// --- where the buttons show: app.css rules, matched against the rendered button ---
type Rule = { sel: string; body: string; media: string };
function rulesOf(src: string): Rule[] {
  const out: Rule[] = [];
  const walk = (from: number, end: number, media: string) => {
    let i = from;
    while (i < end) {
      const open = src.indexOf('{', i);
      if (open < 0 || open >= end) return;
      const head = src.slice(i, open).trim().replace(/\s+/g, ' ');
      let depth = 1;
      let j = open + 1;
      while (depth > 0 && j < src.length) {
        const c = src[j++];
        if (c === '{') depth++;
        else if (c === '}') depth--;
      }
      if (head.startsWith('@media')) walk(open + 1, j - 1, head);
      else if (!head.startsWith('@')) out.push({ sel: head, body: src.slice(open + 1, j - 1), media });
      i = j;
    }
  };
  walk(0, src.length, '');
  return out;
}
const RULES = rulesOf((readFileSync('src/styles/app.css', 'utf8') as string).replace(/\/\*[\s\S]*?\*\//g, ''));
const HIDES = /(?:^|;)\s*(?:opacity\s*:\s*0(?![.\d])|visibility\s*:\s*hidden|display\s*:\s*none)/;
const SHOWS = /(?:^|;)\s*(?:opacity\s*:\s*1|visibility\s*:\s*visible)/;
const PSEUDO = /:(?:hover|focus-visible|focus-within|focus)(?![\w-])/g;
const matches = (el: Element, selector: string): boolean =>
  selector.split(/,(?![^(]*\))/).some((s) => {
    try {
      return el.matches(s.trim().replace(/^$/, '*'));
    } catch {
      return false;
    }
  });
const desktopMedia = (r: Rule) => r.media === '' || /min-width/.test(r.media);
const phoneMedia = (r: Rule) => r.media === '' || /max-width:\s*(?:639|600)px/.test(r.media);
const hidden = (el: Element) => RULES.filter((r) => desktopMedia(r) && HIDES.test(r.body) && matches(el, r.sel));
const shownOn = (el: Element, pseudo: RegExp) =>
  RULES.filter(
    (r) =>
      desktopMedia(r) &&
      SHOWS.test(r.body) &&
      r.sel.split(',').some((s) => pseudo.test(s) && matches(el, s.replace(PSEUDO, ''))),
  );

describe('when the Close button is visible (MF-42/T5)', () => {
  const desktopClose = async () => {
    stubServer();
    await show();
    return within(lineRow('Groceries')).getByRole('button', { name: /^Close\b/ });
  };

  it('on the desktop it is hidden until the row is hovered', async () => {
    const button = await desktopClose();
    expect(hidden(button).length, 'no rule hides the button at rest').toBeGreaterThan(0);
    expect(shownOn(button, /:hover/).length, 'no :hover rule shows it').toBeGreaterThan(0);
  });

  it('on the desktop it shows on keyboard focus and stays focusable', async () => {
    const button = await desktopClose();
    expect(shownOn(button, /:focus-(?:visible|within)/).length, 'no focus rule shows it').toBeGreaterThan(0);
    // display:none or visibility:hidden would take it out of the tab order
    for (const r of hidden(button)) expect(r.body).not.toMatch(/display\s*:\s*none|visibility\s*:\s*hidden/);
  });

  it('on the desktop Undo on a closed line is always visible', async () => {
    stubServer();
    await show();
    const button = within(lineRow('Coffee')).getByRole('button', { name: /^Undo\b/ });
    expect(hidden(button)).toEqual([]);
  });

  it('on the phone it is always visible', async () => {
    stubServer();
    await show({ phone: true });
    await click(within(planPanel()).getByRole('button', { name: /Food/ }));
    const button = within(lineRow('Groceries')).getByRole('button', { name: /^Close\b/ });
    const applying = RULES.filter((r) => phoneMedia(r) && matches(button, r.sel));
    const shown = applying.some((r) => r.media !== '' && SHOWS.test(r.body));
    expect(shown || !applying.some((r) => HIDES.test(r.body))).toBe(true);
  });
});
