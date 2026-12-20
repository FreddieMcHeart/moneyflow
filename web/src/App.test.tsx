import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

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
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument();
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
