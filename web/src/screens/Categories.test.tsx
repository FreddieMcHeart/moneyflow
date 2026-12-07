import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ReactElement } from 'react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CategoriesScreen as CategoriesData, Meta } from '../api';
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
const CAT_COLOURS = { Food: '#e8a87c' };
const NONE = 'var(--cat-none)';
const catOf = (el: Element | null | undefined): string =>
  el ? ((el as HTMLElement).style.getPropertyValue('--cat') || '(unset)') : '(missing element)';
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
    await waitFor(() => expect(catOf(entry('Food'))).toBe('#e8a87c'));
    expect(entry('Food')?.classList.contains('cat-stripe')).toBe(true);
    expect(catOf(entry('Kids'))).toBe(NONE);
    expect(entry('Kids')?.classList.contains('cat-stripe')).toBe(true);
  });

  it('each li.cat-entry-sub has a cat-dot in the parent colour', async () => {
    routedFetch(DATA_C);
    renderColoured(<CategoriesScreen />, '/categories');
    const r = await region();
    const sub = within(r).getByText('Groceries');
    await waitFor(() => expect(catOf(sub.closest('li')?.querySelector('.cat-dot'))).toBe('#e8a87c'));
    expect(catOf(within(r).getByText('Bus').closest('li')?.querySelector('.cat-dot'))).toBe(NONE);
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
    const food = screen.getByLabelText('Colour of Food') as HTMLInputElement;
    expect(food).toHaveAttribute('type', 'color');
    expect(food.value).toBe('#e8a87c');
    expect((screen.getByLabelText('Colour of Rent') as HTMLInputElement).value).toBe('#8fb8de');
    expect((screen.getByLabelText('Colour of Transport') as HTMLInputElement).value).toBe('#000000');
    expect(screen.getAllByRole('button', { name: 'Save' })).toHaveLength(3);
  });

  it('keeps Save disabled until the picked value differs from the stored one', async () => {
    ok();
    renderEdit();
    await region();
    const row = await entry('Food');
    const save = within(row).getByRole('button', { name: 'Save' });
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
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    await userEvent.click(within(await entry('Food')).getByRole('button', { name: 'Save' }));
    expect(await within(await entry('Food')).findByText('Saved')).toBeInTheDocument();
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
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    await userEvent.click(within(await entry('Food')).getByRole('button', { name: 'Save' }));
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
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    await userEvent.click(within(await entry('Food')).getByRole('button', { name: 'Save' }));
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
    expect(screen.queryByRole('button', { name: 'Forget token' })).toBeNull();
    setColour(screen.getByLabelText('Colour of Food'), '#112233');
    for (const b of screen.getAllByRole('button', { name: 'Save' })) expect(b).toBeDisabled();
    expect(within(await entry('Food')).getByText('Enter the write token to save')).toBeInTheDocument();
    expect(putCalls(fetchFn)).toHaveLength(0);
  });

  it('with a token stored hides the token field and shows Forget token, which clears it', async () => {
    ok();
    renderEdit();
    await region();
    expect(screen.queryByLabelText('Write token')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Forget token' }));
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
    const food = (await screen.findByLabelText('Colour of Food')) as HTMLInputElement;
    expect(food.value).toBe('#e8a87c');
    expect(within(await entry('Food')).getByRole('button', { name: 'Save' })).toBeDisabled();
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
