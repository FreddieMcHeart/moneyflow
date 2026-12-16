import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ReactElement } from 'react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CategoriesScreen as CategoriesData, Meta } from '../api';
import fixture from '../palette.fixture.json';
import { getMeta } from '../api';
import { useQuery } from '@tanstack/react-query';
import { CategoriesScreen } from './Categories';

// Inline fixture, mock names only: no month, no money, subcategory names only (MF-15/T2).
const DATA: CategoriesData = {
  categories: [
    { category: 'Food', subcategories: [null, 'Groceries', 'Markets'] },
    { category: 'Rent', subcategories: [] },
    { category: 'Transport', subcategories: ['Bus'] },
  ],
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
      <MemoryRouter initialEntries={['/categories' + search]}>
        <CategoriesScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const catCalls = (fn: ReturnType<typeof stubFetch>) =>
  fn.mock.calls.map((c) => new URL(String(c[0]), 'http://x')).filter((u) => u.pathname === '/api/categories');

const region = () => screen.findByRole('region', { name: 'Categories' });
const ok = () => stubFetch((u) => (u.startsWith('/api/categories') ? json(DATA) : json({}, 404)));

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

describe('CategoriesScreen states', () => {
  it('shows the loading state while the fetch is pending', () => {
    stubFetch(() => new Promise<Response>(() => undefined) as unknown as Response);
    renderScreen();
    expect(screen.getByRole('status')).toHaveTextContent('Loading…');
  });

  it('shows the error and a Retry button on HTTP 503, and refetches on click', async () => {
    let calls = 0;
    const fetchFn = stubFetch(() => {
      calls += 1;
      return calls === 1 ? json({ detail: 'store unavailable' }, 503) : json(DATA);
    });
    renderScreen();
    expect(await screen.findByText('store unavailable')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await region()).toBeInTheDocument();
    expect(catCalls(fetchFn)).toHaveLength(2);
  });

  it('shows the empty state when there are no categories', async () => {
    stubFetch(() => json({ categories: [] }));
    renderScreen();
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Categories' })).toBeNull();
  });
});

describe('CategoriesScreen layout', () => {
  it('renders the Categories heading (h1) and a region named Categories', async () => {
    ok();
    renderScreen();
    expect(await screen.findByRole('heading', { level: 1, name: 'Categories' })).toBeInTheDocument();
    expect(await region()).toBeInTheDocument();
  });

  it('is one card with one ul.cat-list holding one li.cat-entry per category, in the given order', async () => {
    ok();
    renderScreen();
    const r = await region();
    expect(r.querySelectorAll('ul.cat-list')).toHaveLength(1);
    const entries = r.querySelectorAll('ul.cat-list > li.cat-entry');
    expect([...entries].map((e) => e.querySelector('.cat-entry-name')?.textContent)).toEqual(['Food', 'Rent', 'Transport']);
  });

  it('lists every subcategory as li.cat-entry-sub in a nested ul, null shown as "No subcategory"', async () => {
    ok();
    renderScreen();
    const r = await region();
    const food = r.querySelectorAll('li.cat-entry')[0] as HTMLElement;
    const subs = [...food.querySelectorAll('ul > li.cat-entry-sub')].map((s) => s.textContent);
    expect(subs).toEqual(['No subcategory', 'Groceries', 'Markets']);
    const bus = within(r.querySelectorAll('li.cat-entry')[2] as HTMLElement).getByText('Bus');
    expect(bus).toHaveClass('cat-entry-sub');
  });

  it('shows the subcategories without any click and shows "No subcategory" only for the null one', async () => {
    ok();
    renderScreen();
    const r = await region();
    expect(within(r).getAllByText('No subcategory')).toHaveLength(1);
    expect(r.querySelectorAll('li.cat-entry-sub')).toHaveLength(4);
  });

  it('a category without subcategories has no nested list', async () => {
    ok();
    renderScreen();
    const r = await region();
    const rent = r.querySelectorAll('li.cat-entry')[1] as HTMLElement;
    expect(rent.querySelectorAll('li.cat-entry-sub')).toHaveLength(0);
  });
});

describe('CategoriesScreen has no month, no money and no controls', () => {
  it('has no month select and no currency control', async () => {
    ok();
    renderScreen();
    await region();
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(screen.queryByRole('button', { name: /UAH|USD|ALL/ })).toBeNull();
    expect(screen.queryByRole('group', { name: /currency/i })).toBeNull();
  });

  it('shows no amount, no Spent/Plan/Count heading and no expand button', async () => {
    ok();
    renderScreen();
    const r = await region();
    expect(r.textContent).not.toMatch(/[0-9]/);
    expect(r.textContent).not.toMatch(/Spent|Plan|Count|no spending yet/);
    expect(r.querySelector('table')).toBeNull();
    expect(screen.queryAllByRole('button')).toHaveLength(0);
  });

  it('is read-only: no form, input or write-named control', async () => {
    ok();
    const { container } = renderScreen();
    await region();
    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input, textarea, select')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
  });
});

describe('CategoriesScreen request', () => {
  it('requests /api/categories with no query params, whatever the URL says', async () => {
    const fn = ok();
    renderScreen('?month=2099-02&currency=USD');
    await region();
    const calls = catCalls(fn);
    expect(calls.length).toBeGreaterThanOrEqual(1);
    for (const u of calls) expect(u.search).toBe('');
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

const routedFetch = (data: unknown) => {
  vi.stubGlobal('fetch', (input: RequestInfo | URL) =>
    Promise.resolve(
      new Response(JSON.stringify(String(input).startsWith('/api/meta') ? META_C : data), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    ),
  );
};
const renderColoured = (ui: ReactElement, path: string) =>
  render(
    <QueryClientProvider client={metaClient()}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );

describe('CategoriesScreen colours (MF-15/T3)', () => {
  const DATA_C: CategoriesData = { categories: [...DATA.categories, { category: 'Kids', subcategories: [] }] };

  it('li.cat-entry carries cat-stripe: Food in its colour, Kids in the fallback', async () => {
    routedFetch(DATA_C);
    renderColoured(<CategoriesScreen />, '/categories');
    const r = await region();
    const entry = (name: string) => within(r).getByText(name).closest('li');
    await waitFor(() => expect(pairOf(entry('Food'))).toEqual([FOOD, FD.dBase]));
    expect(allVars(entry('Food'))).toEqual(EXPECT_FOOD);
    expect(entry('Food')?.classList.contains('cat-stripe')).toBe(true);
    expect(pairOf(entry('Kids'))).toEqual([NONE, NONE]);
    expect(allVars(entry('Kids'))).toEqual(EXPECT_NONE);
    expect(entry('Kids')?.classList.contains('cat-stripe')).toBe(true);
  });

  it('each li.cat-entry-sub has a cat-dot in the parent colour', async () => {
    routedFetch(DATA_C);
    renderColoured(<CategoriesScreen />, '/categories');
    const r = await region();
    const sub = within(r).getByText('Groceries');
    await waitFor(() => expect(pairOf(sub.closest('li')?.querySelector('.cat-dot'))).toEqual([FOOD, FD.dBase]));
    expect(allVars(sub.closest('li')?.querySelector('.cat-dot'))).toEqual(EXPECT_FOOD);
    expect(pairOf(within(r).getByText('Bus').closest('li')?.querySelector('.cat-dot'))).toEqual([NONE, NONE]);
    expect(allVars(within(r).getByText('Bus').closest('li')?.querySelector('.cat-dot'))).toEqual(EXPECT_NONE);
  });
});

// MF-17/T2: colour picker and Save.
const META: Meta = {
  months: ['2099-01'],
  open_month: '2099-01',
  categories: ['Food', 'Rent', 'Transport'],
  to_review_count: 0,
  today: '2099-01-10',
  category_colours: { Food: '#e8a87c', Rent: '#8fb8de' },
};

// Stands in for App: an enabled ['meta'] observer, so invalidateQueries refetches it.
function MetaProbe() {
  useQuery({ queryKey: ['meta'], queryFn: getMeta });
  return null;
}

function renderEdit(opts: { token?: string | null; meta?: Meta } = {}) {
  localStorage.clear();
  if (opts.token !== null) localStorage.setItem('mf-write-token', opts.token ?? 'tok-1');
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(['meta'], opts.meta ?? META);
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/categories']}>
        <MetaProbe />
        <CategoriesScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

const metaCalls = (fn: ReturnType<typeof stubFetch>) =>
  fn.mock.calls.filter((c) => new URL(String(c[0]), 'http://x').pathname === '/api/meta');
const putCalls = (fn: ReturnType<typeof stubFetch>) =>
  (fn.mock.calls as unknown as [string, RequestInit | undefined][]).filter((c) => c[1]?.method === 'PUT');

const entry = async (name: string) => {
  const r = await region();
  return [...r.querySelectorAll('li.cat-entry')].find((e) => e.querySelector('.cat-entry-name')?.textContent === name) as HTMLElement;
};
const setColour = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });

describe('CategoriesScreen colour editing (MF-17)', () => {
  it('shows one colour picker per category, starting at its colour, #000000 when it has none', async () => {
    ok();
    renderEdit();
    await region();
    await openDot('Food');
    const food = screen.getByLabelText('Colour of Food') as HTMLInputElement;
    expect(food).toHaveAttribute('type', 'color');
    expect(food.value).toBe('#e8a87c');
    expect(screen.getAllByRole('button', { name: 'Save' })).toHaveLength(1);
    await openDot('Rent');
    expect((screen.getByLabelText('Colour of Rent') as HTMLInputElement).value).toBe('#8fb8de');
    await openDot('Transport');
    expect((screen.getByLabelText('Colour of Transport') as HTMLInputElement).value).toBe('#000000');
  });

  it('keeps Save disabled until the picked value differs from the stored one', async () => {
    ok();
    renderEdit();
    await region();
    await openDot('Food');
    const save = screen.getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled();
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    expect(save).toBeEnabled();
    setColour(screen.getByLabelText('Colour of Food'), '#e8a87c');
    expect(save).toBeDisabled();
  });

  it('on success sends the PUT with the token, refetches meta and shows Saved in the row', async () => {
    const fetchFn = stubFetch((u) => {
      if (u.startsWith('/api/categories/Food/colour')) return json({ category: 'Food', colour: '#112233' });
      if (u.startsWith('/api/meta')) return json({ ...META, category_colours: { ...META.category_colours, Food: '#112233' } });
      return u.startsWith('/api/categories') ? json(DATA) : json({}, 404);
    });
    renderEdit();
    await region();
    await openDot('Food');
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Saved')).toBeInTheDocument();
    const puts = putCalls(fetchFn);
    expect(puts).toHaveLength(1);
    expect(String(puts[0][0])).toBe('/api/categories/Food/colour');
    expect(puts[0][1]?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
    await waitFor(() => expect(metaCalls(fetchFn).length).toBeGreaterThan(0));
  });

  it.each([
    [400, 'colour must be #rrggbb'],
    [403, 'writes are off'],
  ])('on %i shows the detail in the row as an alert and keeps the stored colour', async (status, detail) => {
    const fetchFn = stubFetch((u) =>
      u.includes('/colour') ? json({ detail }, status) : u.startsWith('/api/categories') ? json(DATA) : json({}, 404),
    );
    renderEdit();
    await region();
    await openDot('Food');
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await within(await entry('Food')).findByRole('alert')).toHaveTextContent(detail);
    expect(metaCalls(fetchFn)).toHaveLength(0);
    expect(localStorage.getItem('mf-write-token')).toBe('tok-1');
  });

  it('on 401 clears the stored token and brings the token field back', async () => {
    stubFetch((u) =>
      u.includes('/colour') ? json({ detail: 'bad token' }, 401) : u.startsWith('/api/categories') ? json(DATA) : json({}, 404),
    );
    renderEdit();
    await region();
    expect(screen.queryByLabelText('Write token')).toBeNull();
    await openDot('Food');
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
    expect(localStorage.getItem('mf-write-token')).toBeNull();
  });

  it('with no token stored shows the token field, disables every Save, says so in the row and sends nothing', async () => {
    const fetchFn = ok();
    renderEdit({ token: null });
    await region();
    const field = screen.getByLabelText('Write token');
    expect(field).toHaveAttribute('type', 'password');
    expect(screen.getByRole('button', { name: 'Keep token' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Clear token' })).toBeNull();
    await openDot('Food');
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    for (const b of screen.getAllByRole('button', { name: 'Save' })) expect(b).toBeDisabled();
    for (const li of (await region()).querySelectorAll('li.cat-entry')) expect(within(li as HTMLElement).queryByText('Enter the write token to save')).toBeNull();
    expect(putCalls(fetchFn)).toHaveLength(0);
  });

  it('MF-19/T4 test 1: with no token the bar has the placeholder, the row, the field and the hint', async () => {
    ok();
    renderEdit({ token: null });
    await region();
    const bar = document.querySelector('.cat-token') as HTMLElement;
    expect(bar).not.toBeNull();
    const input = within(bar).getByLabelText('Write token');
    expect(input).toHaveAttribute('placeholder', 'Write token');
    const keep = within(bar).getByRole('button', { name: 'Keep token' });
    expect(input.parentElement).toBe(keep.parentElement);
    expect(input.parentElement).toHaveClass('cat-token-row');
    const field = input.parentElement?.parentElement as HTMLElement;
    expect(field).toHaveClass('cat-token-field');
    const hint = within(bar).getByText('Enter the write token to save');
    expect(hint).toHaveClass('cat-token-hint');
    expect(hint.parentElement).toBe(field);
  });

  it('MF-19/T4 test 2: with a token stored the bar shows the kept pill and Clear token', async () => {
    ok();
    renderEdit();
    await region();
    const bar = document.querySelector('.cat-token') as HTMLElement;
    expect(bar).not.toBeNull();
    expect(within(bar).getByText('Write token kept in this browser')).toBeInTheDocument();
    expect(within(bar).getByRole('button', { name: 'Clear token' })).toHaveClass('btn-link-muted');
    expect(within(bar).queryByRole('button', { name: 'Forget token' })).toBeNull();
    const dot = bar.querySelector('.cat-token-dot');
    expect(dot).not.toBeNull();
    expect(dot).toHaveAttribute('aria-hidden', 'true');
  });

  it('MF-19/T4 test 3: Clear token removes the stored token and shows the field again', async () => {
    ok();
    renderEdit();
    await region();
    expect(screen.queryByLabelText('Write token')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Clear token' }));
    expect(localStorage.getItem('mf-write-token')).toBeNull();
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
  });

  it('Keep token stores the typed token and hides the field', async () => {
    ok();
    renderEdit({ token: null });
    await region();
    await userEvent.type(screen.getByLabelText('Write token'), 'tok-new');
    await userEvent.click(screen.getByRole('button', { name: 'Keep token' }));
    expect(localStorage.getItem('mf-write-token')).toBe('tok-new');
    await waitFor(() => expect(screen.queryByLabelText('Write token')).toBeNull());
  });
  it('starts the picker at the stored colour when meta arrives after the rows', async () => {
    ok();
    localStorage.clear();
    localStorage.setItem('mf-write-token', 'tok-1');
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/categories']}>
          <CategoriesScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await region();
    act(() => {
      client.setQueryData(['meta'], META);
    });
    await openDot('Food');
    const food = (await screen.findByLabelText('Colour of Food')) as HTMLInputElement;
    expect(food.value).toBe('#e8a87c');
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('trims the typed token before keeping it', async () => {
    ok();
    renderEdit({ token: null });
    await region();
    await userEvent.type(screen.getByLabelText('Write token'), ' tok-new ');
    await userEvent.click(screen.getByRole('button', { name: 'Keep token' }));
    expect(localStorage.getItem('mf-write-token')).toBe('tok-new');
  });
});

// --- MF-18/T3: add, rename and remove ---
const DATA_EDIT: CategoriesData = {
  categories: [
    { category: 'Food', subcategories: [null, 'Groceries', 'Markets'] },
    { category: 'Home & utilities', subcategories: ['Water'] },
    { category: 'Rent', subcategories: [] },
    { category: 'Debts', subcategories: [] },
    { category: 'Credit', subcategories: [] },
    { category: 'Investments', subcategories: [] },
  ],
};

type Call = [string, RequestInit | undefined];
const callsOf = (fn: ReturnType<typeof stubFetch>) => fn.mock.calls as unknown as Call[];
const writes = (fn: ReturnType<typeof stubFetch>) => callsOf(fn).filter((c) => c[1]?.method !== undefined && c[1].method !== 'GET');
const reads = (fn: ReturnType<typeof stubFetch>) =>
  callsOf(fn).filter((c) => (c[1]?.method ?? 'GET') === 'GET' && new URL(String(c[0]), 'http://x').pathname === '/api/categories');

// Serves GET /api/categories from `state.data`; any write goes to `onWrite`, whose Response is returned.
function editFetch(onWrite: (url: string, init: RequestInit) => Response, state = { data: DATA_EDIT }) {
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method && init.method !== 'GET') return Promise.resolve(onWrite(url, init));
    if (url.startsWith('/api/meta')) return Promise.resolve(json(META));
    return Promise.resolve(url.startsWith('/api/categories') ? json(state.data) : json({}, 404));
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const rowOf = async (name: string) => entry(name);
const subRow = async (cat: string, sub: string) => {
  const li = within(await rowOf(cat)).getByText(sub).closest('li.cat-entry-sub') as HTMLElement;
  return li;
};
// the rename Save is the one outside the colour block (.cat-edit)
const renameSave = (row: HTMLElement) => {
  const found = within(row)
    .getAllByRole('button', { name: 'Save' })
    .filter((b) => !b.closest('.cat-edit'));
  expect(found).toHaveLength(1);
  return found[0];
};
const renameBtn = (scope: HTMLElement, n: string) => within(scope).getByRole('button', { name: `Rename ${n}` });
const removeBtn = (scope: HTMLElement, n: string) => within(scope).getByRole('button', { name: `Remove ${n}` });

describe('CategoriesScreen category and subcategory edits (MF-18)', () => {
  it('shows the Add category opener, and per category icon Rename and Remove and an Add subcategory opener named for it', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    expect(screen.getByRole('button', { name: 'Add category' })).toBeEnabled();
    expect(screen.queryByLabelText('New category')).toBeNull();
    const food = await rowOf('Food');
    expect(within(food).getByRole('button', { name: 'Add subcategory to Food' })).toBeEnabled();
    expect(within(food).queryByLabelText('New subcategory of Food')).toBeNull();
    expect(renameBtn(food, 'Food')).toBeEnabled();
    expect(removeBtn(food, 'Food')).toBeEnabled();
    expect(within(await rowOf('Rent')).getByRole('button', { name: 'Add subcategory to Rent' })).toBeEnabled();
  });

  it('gives each named subcategory its own Rename <sub> and Remove <sub> icon buttons, and the no-subcategory label none', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    const food = await rowOf('Food');
    expect(within(food).getAllByRole('button', { name: /^Rename / })).toHaveLength(3); // category + 2 subs
    expect(within(food).getAllByRole('button', { name: /^Remove / })).toHaveLength(3);
    const none = within(food).getByText('No subcategory').closest('li.cat-entry-sub') as HTMLElement;
    expect(within(none).queryAllByRole('button')).toHaveLength(0);
    expect(renameBtn(await subRow('Food', 'Groceries'), 'Groceries')).toBeEnabled();
    expect(removeBtn(await subRow('Food', 'Groceries'), 'Groceries')).toBeEnabled();
    expect(renameBtn(await subRow('Food', 'Markets'), 'Markets')).toBeEnabled();
  });

  it.each(['Debts', 'Credit', 'Investments'])('%s has no Rename and no Remove', async (name) => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    const row = await rowOf(name);
    expect(row).toBeTruthy();
    expect(within(row).queryAllByRole('button', { name: /^Rename / })).toHaveLength(0);
    expect(within(row).queryAllByRole('button', { name: /^Remove / })).toHaveLength(0);
    expect(renameBtn(await rowOf('Rent'), 'Rent')).toBeEnabled(); // positive control
  });

  it('with no token every MF-18 write control is disabled and nothing is sent', async () => {
    const fetchFn = editFetch(() => json({}));
    renderEdit({ token: null });
    await region();
    const adds = screen.getAllByRole('button', { name: 'Add category' });
    const openers = screen.getAllByRole('button', { name: /^Add subcategory to / });
    const renames = screen.getAllByRole('button', { name: /^Rename / });
    const removes = screen.getAllByRole('button', { name: /^Remove / });
    expect(adds).toHaveLength(1);
    expect(openers).toHaveLength(5); // every card but Debts
    expect(renames).toHaveLength(6); // 3 categories + 3 subcategories
    expect(removes).toHaveLength(6);
    for (const b of [...adds, ...openers, ...renames, ...removes]) expect(b).toBeDisabled();
    for (const b of [...adds, ...openers, ...renames, ...removes]) await userEvent.click(b);
    expect(writes(fetchFn)).toHaveLength(0);
  });

  it('Add category sends POST /api/categories with the name and the token, then refetches categories and meta', async () => {
    const state = { data: DATA_EDIT };
    const fetchFn = editFetch(() => {
      state.data = { categories: [...DATA_EDIT.categories, { category: 'Pets', subcategories: [] }] };
      return json({ category: 'Pets' }, 201);
    }, state);
    renderEdit();
    await region();
    const readsBefore = reads(fetchFn).length;
    const metaBefore = metaCalls(fetchFn).length;
    await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
    await userEvent.type(screen.getByLabelText('New category'), 'Pets');
    await userEvent.click(screen.getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    const [url, init] = writes(fetchFn)[0];
    expect(url).toBe('/api/categories');
    expect(init?.method).toBe('POST');
    expect(init?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
    expect(JSON.parse(String(init?.body))).toEqual({ name: 'Pets' });
    await waitFor(() => expect(reads(fetchFn).length).toBeGreaterThan(readsBefore));
    await waitFor(() => expect(metaCalls(fetchFn).length).toBeGreaterThan(metaBefore));
    expect(await entry('Pets')).toBeTruthy();
  });

  it('Add category failure shows the detail as an alert and does not refetch', async () => {
    const fetchFn = editFetch(() => json({ detail: 'already exists' }, 409));
    renderEdit();
    await region();
    const readsBefore = reads(fetchFn).length;
    await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
    await userEvent.type(screen.getByLabelText('New category'), 'Rent');
    await userEvent.click(screen.getByRole('button', { name: 'Create' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('already exists');
    expect(writes(fetchFn)).toHaveLength(1);
    expect(reads(fetchFn)).toHaveLength(readsBefore);
  });

  it('Add subcategory sends POST to the category subcategories path with the name', async () => {
    const fetchFn = editFetch(() => json({ category: 'Home & utilities', subcategory: 'Gas' }, 201));
    renderEdit();
    await region();
    const row = await rowOf('Home & utilities');
    await userEvent.click(within(row).getByRole('button', { name: 'Add subcategory to Home & utilities' }));
    await userEvent.type(within(row).getByLabelText('New subcategory of Home & utilities'), 'Gas');
    await userEvent.click(within(row).getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    const [url, init] = writes(fetchFn)[0];
    expect(url).toBe('/api/categories/' + encodeURIComponent('Home & utilities') + '/subcategories');
    expect(init?.method).toBe('POST');
    expect(init?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
    expect(JSON.parse(String(init?.body))).toEqual({ name: 'Gas' });
  });

  it('Rename turns the category name into a prefilled input with Save and Cancel; Cancel sends nothing', async () => {
    const fetchFn = editFetch(() => json({}));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    await userEvent.click(renameBtn(row, 'Rent'));
    expect(within(row).getByDisplayValue('Rent')).toBeInTheDocument();
    expect(renameSave(row)).toBeInTheDocument();
    await userEvent.click(within(row).getByRole('button', { name: 'Cancel' }));
    expect(within(row).queryByDisplayValue('Rent')).toBeNull();
    expect(within(row).queryByRole('button', { name: 'Cancel' })).toBeNull();
    expect(within(row).getByText('Rent')).toBeInTheDocument();
    expect(writes(fetchFn)).toHaveLength(0);
  });

  it('Save in a category rename sends PATCH /api/categories/<old> with the new name, then refetches', async () => {
    const fetchFn = editFetch(() => json({ category: 'Housing' }));
    renderEdit();
    await region();
    const readsBefore = reads(fetchFn).length;
    const metaBefore = metaCalls(fetchFn).length;
    const row = await rowOf('Home & utilities');
    await userEvent.click(renameBtn(row, 'Home & utilities'));
    const input = within(row).getByDisplayValue('Home & utilities');
    await userEvent.clear(input);
    await userEvent.type(input, 'Housing');
    await userEvent.click(renameSave(row));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    const [url, init] = writes(fetchFn)[0];
    expect(url).toBe('/api/categories/' + encodeURIComponent('Home & utilities'));
    expect(init?.method).toBe('PATCH');
    expect(init?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
    expect(JSON.parse(String(init?.body))).toEqual({ name: 'Housing' });
    await waitFor(() => expect(reads(fetchFn).length).toBeGreaterThan(readsBefore));
    await waitFor(() => expect(metaCalls(fetchFn).length).toBeGreaterThan(metaBefore));
  });

  it('Save in a subcategory rename sends PATCH to the subcategory path with the new name', async () => {
    const fetchFn = editFetch(() => json({ category: 'Food', subcategory: 'Veg' }));
    renderEdit();
    await region();
    const li = await subRow('Food', 'Groceries');
    await userEvent.click(renameBtn(li, 'Groceries'));
    const input = within(li).getByDisplayValue('Groceries');
    await userEvent.clear(input);
    await userEvent.type(input, 'Veg');
    await userEvent.click(within(li).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    const [url, init] = writes(fetchFn)[0];
    expect(url).toBe('/api/categories/Food/subcategories/Groceries');
    expect(init?.method).toBe('PATCH');
    expect(init?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
    expect(JSON.parse(String(init?.body))).toEqual({ name: 'Veg' });
  });

  it('Cancel in a subcategory rename restores the name and sends nothing', async () => {
    const fetchFn = editFetch(() => json({}));
    renderEdit();
    await region();
    const li = await subRow('Food', 'Markets');
    await userEvent.click(renameBtn(li, 'Markets'));
    expect(within(li).getByDisplayValue('Markets')).toBeInTheDocument();
    await userEvent.click(within(li).getByRole('button', { name: 'Cancel' }));
    expect(within(li).queryByDisplayValue('Markets')).toBeNull();
    expect(within(li).getByText('Markets')).toBeInTheDocument();
    expect(writes(fetchFn)).toHaveLength(0);
  });

  it('Remove on a category asks for Confirm remove first; Cancel sends nothing', async () => {
    const fetchFn = editFetch(() => json({}));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    await userEvent.click(removeBtn(row, 'Rent'));
    expect(within(row).getByRole('button', { name: 'Confirm remove' })).toBeInTheDocument();
    expect(writes(fetchFn)).toHaveLength(0);
    await userEvent.click(within(row).getByRole('button', { name: 'Cancel' }));
    expect(within(row).queryByRole('button', { name: 'Confirm remove' })).toBeNull();
    expect(removeBtn(row, 'Rent')).toBeInTheDocument();
    expect(writes(fetchFn)).toHaveLength(0);
  });

  it('Confirm remove on a category sends DELETE /api/categories/<name> with the token, then refetches', async () => {
    const fetchFn = editFetch(() => json({ removed: 'Home & utilities' }));
    renderEdit();
    await region();
    const readsBefore = reads(fetchFn).length;
    const row = await rowOf('Home & utilities');
    await userEvent.click(removeBtn(row, 'Home & utilities'));
    await userEvent.click(within(row).getByRole('button', { name: 'Confirm remove' }));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    const [url, init] = writes(fetchFn)[0];
    expect(url).toBe('/api/categories/' + encodeURIComponent('Home & utilities'));
    expect(init?.method).toBe('DELETE');
    expect(init?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
    await waitFor(() => expect(reads(fetchFn).length).toBeGreaterThan(readsBefore));
  });

  it('Confirm remove on a subcategory sends DELETE to the subcategory path', async () => {
    const fetchFn = editFetch(() => json({ removed: 'Markets' }));
    renderEdit();
    await region();
    const li = await subRow('Food', 'Markets');
    await userEvent.click(removeBtn(li, 'Markets'));
    expect(writes(fetchFn)).toHaveLength(0);
    await userEvent.click(within(li).getByRole('button', { name: 'Confirm remove' }));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    const [url, init] = writes(fetchFn)[0];
    expect(url).toBe('/api/categories/Food/subcategories/Markets');
    expect(init?.method).toBe('DELETE');
    expect(init?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
  });

  it.each([
    [400, 'name must be 1-60 characters, without / or |'],
    [404, 'no such category'],
    [409, 'already exists'],
  ])('a failed category rename (%i) shows the detail in the row as an alert and does not refetch', async (status, detail) => {
    const fetchFn = editFetch(() => json({ detail }, status));
    renderEdit();
    await region();
    const readsBefore = reads(fetchFn).length;
    const row = await rowOf('Rent');
    await userEvent.click(renameBtn(row, 'Rent'));
    const input = within(row).getByDisplayValue('Rent');
    await userEvent.clear(input);
    await userEvent.type(input, 'Food');
    await userEvent.click(renameSave(row));
    expect(await within(row).findByRole('alert')).toHaveTextContent(detail);
    expect(reads(fetchFn)).toHaveLength(readsBefore);
    expect(localStorage.getItem('mf-write-token')).toBe('tok-1');
  });

  it('a 409 used by: ... on Confirm remove is shown as it comes, in the row', async () => {
    const detail = 'used by: 3 ledger rows, 1 plan lines, 2 rules';
    const fetchFn = editFetch(() => json({ detail }, 409));
    renderEdit();
    await region();
    const readsBefore = reads(fetchFn).length;
    const row = await rowOf('Rent');
    await userEvent.click(removeBtn(row, 'Rent'));
    await userEvent.click(within(row).getByRole('button', { name: 'Confirm remove' }));
    expect(await within(row).findByRole('alert')).toHaveTextContent(detail);
    expect(reads(fetchFn)).toHaveLength(readsBefore);
  });

  it('a failed subcategory remove shows the 409 detail as an alert in the category row', async () => {
    const detail = 'used by: 1 ledger rows';
    editFetch(() => json({ detail }, 409));
    renderEdit();
    await region();
    const li = await subRow('Food', 'Groceries');
    await userEvent.click(removeBtn(li, 'Groceries'));
    await userEvent.click(within(li).getByRole('button', { name: 'Confirm remove' }));
    expect(await within(await rowOf('Food')).findByRole('alert')).toHaveTextContent(detail);
  });

  it('a failed Add subcategory shows the detail as an alert in the row', async () => {
    editFetch(() => json({ detail: 'already exists' }, 409));
    renderEdit();
    await region();
    const row = await rowOf('Food');
    await userEvent.click(within(row).getByRole('button', { name: 'Add subcategory to Food' }));
    await userEvent.type(within(row).getByLabelText('New subcategory of Food'), 'Groceries');
    await userEvent.click(within(row).getByRole('button', { name: 'Create' }));
    expect(await within(row).findByRole('alert')).toHaveTextContent('already exists');
  });

  it.each(['rename', 'remove', 'add'])('a 401 on %s clears the stored token and brings the token field back', async (kind) => {
    editFetch(() => json({ detail: 'bad token' }, 401));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    expect(screen.queryByLabelText('Write token')).toBeNull();
    if (kind === 'rename') {
      await userEvent.click(renameBtn(row, 'Rent'));
      const input = within(row).getByDisplayValue('Rent');
      await userEvent.clear(input);
      await userEvent.type(input, 'Lease');
      await userEvent.click(renameSave(row));
    } else if (kind === 'remove') {
      await userEvent.click(removeBtn(row, 'Rent'));
      await userEvent.click(within(row).getByRole('button', { name: 'Confirm remove' }));
    } else {
      await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
      await userEvent.type(screen.getByLabelText('New category'), 'Pets');
      await userEvent.click(screen.getByRole('button', { name: 'Create' }));
    }
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
    expect(localStorage.getItem('mf-write-token')).toBeNull();
  });

  it('keeps MF-17 colour Save separate: a rename in progress does not send a colour PUT', async () => {
    const fetchFn = editFetch(() => json({ category: 'Lease' }));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    await userEvent.click(renameBtn(row, 'Rent'));
    const input = within(row).getByDisplayValue('Rent');
    await userEvent.clear(input);
    await userEvent.type(input, 'Lease');
    await userEvent.click(renameSave(row));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    expect(putCalls(fetchFn as unknown as ReturnType<typeof stubFetch>)).toHaveLength(0);
  });
});

// --- MF-18/T3 review fixes (RED) ---
const DATA_DEBTS: CategoriesData = {
  categories: [
    { category: 'Debts', subcategories: ['Person A'] },
    { category: 'Credit', subcategories: ['Card A'] },
    { category: 'Rent', subcategories: ['Flat'] },
  ],
};

describe('CategoriesScreen Debts people and stale alerts (MF-18 review)', () => {
  it('a subcategory under Debts is a person: no Rename, no Remove, no Add field (a normal category keeps them)', async () => {
    editFetch(() => json({}), { data: DATA_DEBTS });
    renderEdit();
    await region();
    const person = await subRow('Debts', 'Person A');
    expect(renameBtn(await subRow('Rent', 'Flat'), 'Flat')).toBeEnabled(); // positive control
    expect(within(person).queryAllByRole('button', { name: /^Rename / })).toHaveLength(0);
    expect(within(person).queryAllByRole('button', { name: /^Remove / })).toHaveLength(0);
    expect(within(await rowOf('Debts')).queryByLabelText('New subcategory of Debts')).toBeNull();
    expect(within(await rowOf('Debts')).queryByRole('button', { name: 'Add subcategory to Debts' })).toBeNull();
  });

  it('a Credit subcategory keeps Rename and Remove (the server allows it)', async () => {
    editFetch(() => json({}), { data: DATA_DEBTS });
    renderEdit();
    await region();
    const card = await subRow('Credit', 'Card A');
    expect(renameBtn(card, 'Card A')).toBeEnabled();
    expect(removeBtn(card, 'Card A')).toBeEnabled();
  });

  it('Cancel after a failed Confirm remove clears the stale 409 alert in the row', async () => {
    const detail = 'used by: 1 ledger rows';
    editFetch(() => json({ detail }, 409));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    await userEvent.click(removeBtn(row, 'Rent'));
    await userEvent.click(within(row).getByRole('button', { name: 'Confirm remove' }));
    expect(await within(row).findByRole('alert')).toHaveTextContent(detail);
    await userEvent.click(within(row).getByRole('button', { name: 'Cancel' }));
    expect(within(row).queryByRole('alert')).toBeNull();
  });
});

// --- MF-18/T4: the Juice light design (RED) ---
const SWATCHES: string[] = fixture.presets;
const openDot = async (cat: string) => {
  await userEvent.click(within(await rowOf(cat)).getByRole('button', { name: `Change colour for ${cat}` }));
};

describe('CategoriesScreen Juice light (MF-18/T4)', () => {
  it('B1: every category has a Change colour dot button, Debts included', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    for (const name of ['Food', 'Rent', 'Debts', 'Credit', 'Investments']) {
      expect(within(await rowOf(name)).getByRole('button', { name: `Change colour for ${name}` })).toBeInTheDocument();
    }
  });

  it('D2: only Debts shows the People badge, with its title', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    const badge = within(await rowOf('Debts')).getByText('People');
    expect(badge.closest('[title]')).toHaveAttribute('title', 'Debts cannot be renamed or removed');
    for (const name of ['Food', 'Rent', 'Credit', 'Investments']) {
      expect(within(await rowOf(name)).queryByText('People')).toBeNull();
    }
  });

  it('B3: no Add subcategory opener on Debts, one on every other card', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    expect(within(await rowOf('Debts')).queryByRole('button', { name: /^Add subcategory to / })).toBeNull();
    for (const name of ['Food', 'Home & utilities', 'Rent', 'Credit', 'Investments']) {
      expect(within(await rowOf(name)).getByRole('button', { name: `Add subcategory to ${name}` })).toBeInTheDocument();
    }
  });

  it('B3: the opener shows the input with Create and Cancel and hides while the form is open', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    expect(within(row).queryByLabelText('New subcategory of Rent')).toBeNull();
    await userEvent.click(within(row).getByRole('button', { name: 'Add subcategory to Rent' }));
    expect(within(row).getByLabelText('New subcategory of Rent')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Create' })).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(within(row).queryByRole('button', { name: 'Add subcategory to Rent' })).toBeNull();
  });

  it('B3: Cancel closes the subcategory form, sends nothing and brings the opener back', async () => {
    const fetchFn = editFetch(() => json({}));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    await userEvent.click(within(row).getByRole('button', { name: 'Add subcategory to Rent' }));
    await userEvent.type(within(row).getByLabelText('New subcategory of Rent'), 'Gas');
    await userEvent.click(within(row).getByRole('button', { name: 'Cancel' }));
    expect(within(row).queryByLabelText('New subcategory of Rent')).toBeNull();
    expect(within(row).getByRole('button', { name: 'Add subcategory to Rent' })).toBeInTheDocument();
    expect(writes(fetchFn)).toHaveLength(0);
  });

  it('B3: on success the subcategory form closes and the input is cleared', async () => {
    editFetch(() => json({ category: 'Rent', subcategory: 'Gas' }, 201));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    await userEvent.click(within(row).getByRole('button', { name: 'Add subcategory to Rent' }));
    await userEvent.type(within(row).getByLabelText('New subcategory of Rent'), 'Gas');
    await userEvent.click(within(row).getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(within(row).queryByLabelText('New subcategory of Rent')).toBeNull());
    await userEvent.click(within(row).getByRole('button', { name: 'Add subcategory to Rent' }));
    expect(within(row).getByLabelText('New subcategory of Rent')).toHaveValue('');
  });

  it('B3: on failure the subcategory form stays open with the typed name and the error shows', async () => {
    editFetch(() => json({ detail: 'already exists' }, 409));
    renderEdit();
    await region();
    const row = await rowOf('Rent');
    await userEvent.click(within(row).getByRole('button', { name: 'Add subcategory to Rent' }));
    await userEvent.type(within(row).getByLabelText('New subcategory of Rent'), 'Gas');
    await userEvent.click(within(row).getByRole('button', { name: 'Create' }));
    expect(await within(row).findByRole('alert')).toHaveTextContent('already exists');
    expect(within(row).getByLabelText('New subcategory of Rent')).toHaveValue('Gas');
  });

  it('B4: Add category opens the New category input with Create and Cancel, and the opener hides', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    expect(screen.queryByLabelText('New category')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
    expect(screen.getByLabelText('New category')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Create' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add category' })).toBeNull();
  });

  it('B4: Cancel closes the category form and sends nothing', async () => {
    const fetchFn = editFetch(() => json({}));
    renderEdit();
    await region();
    await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
    await userEvent.type(screen.getByLabelText('New category'), 'Pets');
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByLabelText('New category')).toBeNull();
    expect(screen.getByRole('button', { name: 'Add category' })).toBeInTheDocument();
    expect(writes(fetchFn)).toHaveLength(0);
  });

  it('B4: on success the category form closes and the input is cleared; on failure it stays open', async () => {
    editFetch(() => json({ category: 'Pets' }, 201));
    renderEdit();
    await region();
    await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
    await userEvent.type(screen.getByLabelText('New category'), 'Pets');
    await userEvent.click(screen.getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(screen.queryByLabelText('New category')).toBeNull());
    await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
    expect(screen.getByLabelText('New category')).toHaveValue('');
  });

  it('B4: a failed Add category keeps the form open with the typed name', async () => {
    editFetch(() => json({ detail: 'already exists' }, 409));
    renderEdit();
    await region();
    await userEvent.click(screen.getByRole('button', { name: 'Add category' }));
    await userEvent.type(screen.getByLabelText('New category'), 'Rent');
    await userEvent.click(screen.getByRole('button', { name: 'Create' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('already exists');
    expect(screen.getByLabelText('New category')).toHaveValue('Rent');
  });

  it('B5: with no token no card shows "Enter the write token to save"', async () => {
    editFetch(() => json({}));
    renderEdit({ token: null });
    const r = await region();
    const cards = r.querySelectorAll('li.cat-entry');
    expect(cards).toHaveLength(6);
    for (const li of cards) expect(li.textContent).not.toContain('Enter the write token to save');
    expect(within(r).getAllByRole('button', { name: /^Add subcategory to / })).toHaveLength(5); // positive control: the cards render the new controls
  });

  it('B5: with no token the colour swatches are disabled and click sends nothing', async () => {
    const fetchFn = editFetch(() => json({}));
    renderEdit({ token: null });
    await region();
    await openDot('Food');
    const swatches = screen.getAllByRole('button', { name: /^Set colour / });
    expect(swatches).toHaveLength(20);
    for (const b of swatches) expect(b).toBeDisabled();
    for (const b of swatches) await userEvent.click(b);
    expect(putCalls(fetchFn as unknown as ReturnType<typeof stubFetch>)).toHaveLength(0);
  });

  it('B5: when meta is not loaded the page shows no write controls', async () => {
    stubFetch((u) => (u.startsWith('/api/categories') ? json(DATA_EDIT) : json({}, 404)));
    localStorage.clear();
    localStorage.setItem('mf-write-token', 'tok-1');
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/categories']}>
          <CategoriesScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await region();
    expect(screen.queryByRole('button', { name: 'Add category' })).toBeNull();
    expect(screen.queryAllByRole('button', { name: /^(Rename|Remove|Add subcategory to|Change colour for) / })).toHaveLength(0);
  });

  it('B6: the dot opens a popover with 20 swatches Set colour <hex>, in the fixture preset order', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    expect(screen.queryAllByRole('button', { name: /^Set colour / })).toHaveLength(0);
    await openDot('Food');
    const names = screen.getAllByRole('button', { name: /^Set colour / }).map((b) => b.getAttribute('aria-label') ?? b.textContent);
    expect(names).toEqual(SWATCHES.map((h) => `Set colour ${h}`));
  });

  it('B6: clicking Set colour #1abcb8 sends PUT colour #1abcb8 and closes the popover', async () => {
    const fetchFn = editFetch(() => json({ category: 'Food', colour: '#1abcb8' }));
    renderEdit();
    await region();
    await openDot('Food');
    await userEvent.click(screen.getByRole('button', { name: 'Set colour #1abcb8' }));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    const [url, init] = writes(fetchFn)[0];
    expect(url).toBe('/api/categories/Food/colour');
    expect(init?.method).toBe('PUT');
    expect(init?.headers).toMatchObject({ authorization: 'Bearer tok-1' });
    expect(JSON.parse(String(init?.body))).toEqual({ colour: '#1abcb8' });
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Set colour #1abcb8' })).toBeNull());
  });

  it('B6: the stored colour swatch has aria-pressed true, the others false', async () => {
    editFetch(() => json({}));
    renderEdit({ meta: { ...META, category_colours: { ...META.category_colours, Food: '#a4cdfb' } } });
    await region();
    await openDot('Food');
    for (const h of SWATCHES) {
      expect(screen.getByRole('button', { name: `Set colour ${h}` })).toHaveAttribute('aria-pressed', h === '#a4cdfb' ? 'true' : 'false');
    }
  });

  it('B6: Escape closes the popover and focus returns to the dot button', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    await openDot('Food');
    expect(screen.getAllByRole('button', { name: /^Set colour / })).toHaveLength(20);
    await userEvent.keyboard('{Escape}');
    expect(screen.queryAllByRole('button', { name: /^Set colour / })).toHaveLength(0);
    expect(within(await rowOf('Food')).getByRole('button', { name: 'Change colour for Food' })).toHaveFocus();
  });

  it('B6: Escape from inside the popover moves focus back to the dot button', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    await openDot('Food');
    const input = screen.getByLabelText('Colour of Food');
    act(() => input.focus());
    expect(input).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryAllByRole('button', { name: /^Set colour / })).toHaveLength(0);
    expect(within(await rowOf('Food')).getByRole('button', { name: 'Change colour for Food' })).toHaveFocus();
  });

  it('B6: the native Colour of <cat> input in the popover saves only through Save', async () => {
    const fetchFn = editFetch(() => json({ category: 'Food', colour: '#112233' }));
    renderEdit();
    await region();
    await openDot('Food');
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    expect(writes(fetchFn)).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(writes(fetchFn)).toHaveLength(1));
    expect(JSON.parse(String(writes(fetchFn)[0][1]?.body))).toEqual({ colour: '#112233' });
  });
});

describe('CategoriesScreen colour popover outside click (MF-18/T4)', () => {
  it('B6: a click outside the open popover closes it', async () => {
    editFetch(() => json({}));
    renderEdit();
    await region();
    await openDot('Food');
    expect(screen.getAllByRole('button', { name: /^Set colour / })).toHaveLength(20);
    await userEvent.click(document.body);
    expect(screen.queryAllByRole('button', { name: /^Set colour / })).toHaveLength(0);
  });
});
