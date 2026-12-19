import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta, TransactionsScreen as TxData, TxRow } from './api';
import metaMock from './mocks/meta.json';
import { TransactionsScreen } from './screens/Transactions';
import { pickOption } from './test/select';

// MF-38/T7c review findings (red first). Mock data only.
const META = metaMock as unknown as Meta;
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const row = (id: string): TxRow => ({
  transaction_id: id, part: 0, date: '2099-01-02', description: 'Row ' + id, account: 'Main card',
  category: 'Food', subcategory: 'Groceries', amount: '-120.50', currency: 'UAH', amount_uah: null,
  mcc: null, editable: true, ruled: false,
});
const TX: TxData = {
  month: '2099-01', to_review: [],
  groups: [{ category: 'Food', subcategory: 'Groceries', count: 2, total: '-241.00', rows: [row('tx-1'), row('tx-2')] }],
};
const CATS = { categories: [{ category: 'Food', subcategories: [null, 'Bakery', 'Groceries'] }, { category: 'Fun', subcategories: ['Cinema'] }] };

function stub(undoStatus = 200) {
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.startsWith('/api/meta')) return Promise.resolve(json(META));
    if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
    if (/^\/api\/transactions\/[^/]+\/history/.test(url)) return Promise.resolve(json([]));
    if (/^\/api\/transactions\/[^/]+\/category/.test(url)) {
      if (init?.method === 'DELETE') return Promise.resolve(json({ detail: 'boom' }, undoStatus));
      return Promise.resolve(json({}));
    }
    if (url.startsWith('/api/transactions')) return Promise.resolve(json(TX));
    return Promise.resolve(json({}));
  }));
}
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(['meta'], META);
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/transactions']}><TransactionsScreen /></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => {
  localStorage.clear();
  localStorage.setItem('mf-write-token', 'tok-1');
  vi.stubGlobal('matchMedia', () => ({ matches: false, media: '', onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }));
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); localStorage.clear(); });

const editBtn = async (id: string) => {
  const r = (await screen.findByText('Row ' + id)).closest('tr') as HTMLElement;
  return within(r).getByRole('button', { name: 'Edit category' });
};

describe('finding 1: modal focus', () => {
  it('moves focus into the dialog on open', async () => {
    stub(); mount();
    await userEvent.click(await editBtn('tx-1'));
    const dlg = await screen.findByRole('dialog', { name: 'Change category' });
    await waitFor(() => expect(dlg.contains(document.activeElement)).toBe(true));
    expect(document.activeElement).not.toBe(dlg);
  });
  it('keeps Tab inside the dialog (wraps both ways)', async () => {
    stub(); mount();
    await userEvent.click(await editBtn('tx-1'));
    const dlg = await screen.findByRole('dialog', { name: 'Change category' });
    await waitFor(() => expect(dlg.contains(document.activeElement)).toBe(true));
    for (let i = 0; i < 12; i++) {
      await userEvent.tab();
      expect(dlg.contains(document.activeElement)).toBe(true);
    }
    for (let i = 0; i < 12; i++) {
      await userEvent.tab({ shift: true });
      expect(dlg.contains(document.activeElement)).toBe(true);
    }
  });
  it.each(['Escape', 'Cancel', 'Save'])('returns focus to the edit control on %s', async (how) => {
    stub(); mount();
    const opener = await editBtn('tx-1');
    await userEvent.click(opener);
    const dlg = await screen.findByRole('dialog', { name: 'Change category' });
    if (how === 'Escape') await userEvent.keyboard('{Escape}');
    else if (how === 'Cancel') await userEvent.click(within(dlg).getByRole('button', { name: 'Cancel' }));
    else {
      await pickOption(userEvent, within(dlg).getByLabelText('Category'), 'Fun');
      await userEvent.click(within(dlg).getByRole('button', { name: 'Save' }));
    }
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(document.activeElement).toBe(await editBtn('tx-1'));
  });
});

async function save(id: string) {
  await userEvent.click(await editBtn(id));
  const dlg = await screen.findByRole('dialog', { name: 'Change category' });
  await pickOption(userEvent, within(dlg).getByLabelText('Category'), 'Fun');
  await userEvent.click(within(dlg).getByRole('button', { name: 'Save' }));
  await screen.findByRole('status');
}

describe('finding 2: toast timer restarts on each save', () => {
  it('saving B 6 s after A leaves B its full 8 s', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    stub(); mount();
    await save('tx-1');
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(screen.getByRole('status')).toBeInTheDocument();
    await save('tx-2');
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(screen.queryByRole('status')).not.toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
    expect(screen.queryByRole('status')).toBeNull();
  });
});

describe('finding 3: failed Undo keeps the toast', () => {
  it('a 500 on Undo leaves a status toast with an error text', async () => {
    stub(500); mount();
    await save('tx-1');
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Undo failed, try again'));
    expect(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' })).toBeEnabled();
  });
  it('a successful Undo still clears the toast', async () => {
    stub(200); mount();
    await save('tx-1');
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
  });
});
