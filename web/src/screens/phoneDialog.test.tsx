import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { TxRow } from '../api';
import { TransactionEditor } from './TransactionEditor';

// Made-up data only.
const ROW: TxRow = {
  transaction_id: 'tx-1', part: 0, date: '2099-01-02', description: 'Made up row', account: 'Card',
  category: 'Food', subcategory: null, amount: '-1.00', currency: 'UAH', amount_uah: null,
  mcc: null, editable: true, ruled: false, salary: false,
};

afterEach(() => vi.unstubAllGlobals());

describe('Change category dialog', () => {
  it('is rendered into document.body, so a table that stacks on a phone cannot paint over it', async () => {
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) =>
      Promise.resolve(new Response(String(input).includes('/history') ? '[]' : '{"categories":[]}', { status: 200, headers: { 'content-type': 'application/json' } }))));
    const onRow = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <div className="data-table-wrap" onClick={onRow}>
          <TransactionEditor row={ROW} onClose={() => undefined} />
        </div>
      </QueryClientProvider>,
    );
    const dialog = screen.getByRole('dialog', { name: 'Change category' });
    expect(dialog.closest('.data-table-wrap')).toBeNull();
    expect(dialog.parentElement?.parentElement).toBe(document.body);
    await userEvent.click(within(dialog).getByRole('heading', { name: 'Change category' }));
    expect(onRow).not.toHaveBeenCalled();
  });
});
