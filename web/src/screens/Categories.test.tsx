import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import type { ReactElement } from 'react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CategoriesScreen as CategoriesData } from '../api';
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
