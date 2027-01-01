import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { baseCurrency, setBaseCurrency } from './format';
import meta from './mocks/meta.json';
import months from './mocks/months.ALL.json';

beforeEach(() => {
  // no network in tests: any fetch fails
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no network in tests')));
});
afterEach(() => {
  vi.unstubAllGlobals();
});

function at(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe('App routes', () => {
  it('/ with no open cycle (404) shows the empty state at once: the app does not retry a 404 (T7 review)', async () => {
    const fetchFn = vi.fn((input: RequestInfo | URL) =>
      String(input).includes('/api/cycle')
        ? Promise.resolve(new Response(JSON.stringify({ detail: 'no such month' }), { status: 404, headers: { 'content-type': 'application/json' } }))
        : Promise.reject(new Error('no network in tests')),
    );
    vi.stubGlobal('fetch', fetchFn);
    at('/');
    expect(await screen.findByText('Load your bank rows')).toBeInTheDocument();
    expect(fetchFn.mock.calls.filter(([u]) => String(u).includes('/api/cycle'))).toHaveLength(1);
  });

  it('/categories renders the Categories screen, not the placeholder', async () => {
    at('/categories');
    expect(await screen.findByRole('heading', { level: 1, name: 'Categories' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Coming in MF-10/T4' })).toBeNull();
  });

  it('/plan renders the Plan screen, not the placeholder', async () => {
    at('/plan');
    expect(await screen.findByRole('heading', { level: 1, name: 'Plan' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Coming in MF-10/T4' })).toBeNull();
  });

  it('/transactions renders the Transactions screen', async () => {
    at('/transactions');
    expect(await screen.findByRole('heading', { level: 1, name: 'Transactions' })).toBeInTheDocument();
  });

  it('/accounts renders the Accounts screen (MF-36/T3)', async () => {
    at('/accounts');
    expect(await screen.findByRole('heading', { level: 1, name: 'Accounts' })).toBeInTheDocument();
  });

  it('/months renders the Months screen', async () => {
    at('/months');
    expect(await screen.findByRole('heading', { level: 1, name: 'Months' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Coming in MF-10/T3' })).toBeNull();
  });
});

describe('the base currency from meta (MF-50/T5 A3)', () => {
  afterEach(() => {
    setBaseCurrency('UAH');
    localStorage.clear();
  });

  const answerWith = (served: object) =>
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        const body = url.startsWith('/api/meta') ? served : url.startsWith('/api/months') ? months : null;
        return body
          ? Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } }))
          : Promise.reject(new Error('no network in tests'));
      }),
    );
  const pageText = () => document.querySelector('main')?.textContent ?? '';

  it('a page shows € when meta says EUR', async () => {
    answerWith({ ...meta, base_currency: 'EUR' });
    at('/months');
    await screen.findByRole('region', { name: 'Overview' });
    await waitFor(() => expect(pageText()).toContain('€'));
  });

  it('a meta with no base_currency means UAH, whatever was kept', async () => {
    setBaseCurrency('EUR');
    const older: Record<string, unknown> = { ...meta };
    delete older.base_currency;
    answerWith(older);
    at('/months');
    await screen.findByRole('region', { name: 'Overview' });
    await waitFor(() => expect(baseCurrency()).toBe('UAH'));
    expect(screen.getByRole('region', { name: 'Overview' }).textContent).toContain('₴');
  });
});
