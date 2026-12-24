import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta, TransactionsScreen as TxData } from '../api';
import metaMock from '../mocks/meta.json';
import { TransactionsScreen } from './Transactions';

// MF-27/T2 (red): rows 24 and 27 markup in the Transactions screen.
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });
const TX = {
  month: '2099-01',
  groups: [],
  not_counted: [],
  to_review: [
    {
      transaction_id: 'a', part: 0, date: '2099-01-02', description: 'Row a', account: 'Main card', category: null,
      subcategory: null, amount: '-120.50', currency: 'UAH', amount_uah: null, mcc: '5411',
    },
  ],
} as unknown as TxData;

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, media: '', onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }));
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(String(input).startsWith('/api/meta') ? json(metaMock as unknown as Meta) : json(TX))));
});
afterEach(() => vi.unstubAllGlobals());

async function renderReview() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/transactions?month=2099-01']}>
        <TransactionsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.findByText('5411');
}

describe('MF-27/T2 Transactions markup', () => {
  it('row 24: the MCC cell has class col-mcc', async () => {
    const cell = await renderReview();
    expect(cell.closest('td')?.classList.contains('col-mcc')).toBe(true);
  });

  it('row 27: the date cell has class col-date (markup needs a class; none today)', async () => {
    await renderReview();
    expect(screen.getByText('2099-01-02').closest('td')?.classList.contains('col-date')).toBe(true);
  });
});
