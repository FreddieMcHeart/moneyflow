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
  // T3 builds Months and Transactions, T4 builds Plan and Categories (tasks.json)
  it.each([
    ['/categories', 'Coming in MF-10/T4'],
  ])('%s shows the headline "%s"', (path, text) => {
    at(path);
    expect(screen.queryByRole('heading', { name: text })).toBeInTheDocument();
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

  it('/months renders the Months screen', async () => {
    at('/months');
    expect(await screen.findByRole('heading', { level: 1, name: 'Months' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Coming in MF-10/T3' })).toBeNull();
  });
});
