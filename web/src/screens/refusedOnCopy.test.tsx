import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { noBank } from '../test/bankLoad';
import type { AccountsScreen as AccountsData, CashEdit, CycleScreen, TransactionsScreen as TxData } from '../api';
import cycleMock from '../mocks/cycle.json';
import metaMock from '../mocks/meta.json';
import { AccountsScreen } from './Accounts';
import { ThisCycleScreen } from './ThisCycle';
import { TransactionsScreen } from './Transactions';

// MF-53/T3: a write refused on a read-only copy shows the API's text. Mock data only.

const COPY = 'This is a copy, changes are off';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const refuse = (status: number) => json({ detail: status === 409 ? COPY : 'mock failure' }, status);

function show(screenElement: ReactElement) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{screenElement}</MemoryRouter>
    </QueryClientProvider>,
  );
}

// The toast after a refused write: the given text, not the other one, and its button.
async function expectToast(text: string, gone: string, button: string) {
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent(text));
  const toast = screen.getByRole('status');
  expect(toast).not.toHaveTextContent(gone);
  expect(within(toast).getByRole('button', { name: button })).toBeInTheDocument();
}

beforeEach(() => {
  localStorage.clear();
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
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

// write answers the n-th PUT (from 0)
function showCycle(write: (n: number) => Response) {
  const data: CycleScreen = {
    ...(cycleMock as unknown as CycleScreen),
    headline: { ...(cycleMock as unknown as CycleScreen).headline, month: '2099-01', open: true },
    categories: [],
    coming_up: [{ category: 'Rent', subcategory: null, plan: '500.00', spent: '100.00', left: '400.00', due: '2099-01-12', days: 2 }],
    due_left: '400.00',
    due_set: true,
    to_review: [],
  };
  let puts = 0;
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url === '/api/bank-load') return Promise.resolve(noBank());
    if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
    if ((init?.method ?? 'GET') !== 'GET') return Promise.resolve(write(puts++));
    if (url.startsWith('/api/cycle')) return Promise.resolve(json(data));
    return Promise.reject(new Error('unexpected url ' + url));
  });
  show(<ThisCycleScreen />);
}

const closeRent = async () => userEvent.click(await screen.findByRole('button', { name: 'Close Rent' }));

describe('MF-53/T3 Close on a plan line', () => {
  it('1: refused with 409 shows the API text and keeps Retry', async () => {
    showCycle(() => refuse(409));
    await closeRent();
    await expectToast(COPY, 'Close failed, try again', 'Retry');
  });

  it('5: failed with 500 keeps the old text', async () => {
    showCycle(() => refuse(500));
    await closeRent();
    await expectToast('Close failed, try again', 'mock failure', 'Retry');
  });

  it('2: Undo from the toast refused with 409 shows the API text', async () => {
    showCycle((n) => (n === 0 ? json({ updated: 1 }) : refuse(409)));
    await closeRent();
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Rent is closed'));
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }));
    await expectToast(COPY, 'Undo failed, try again', 'Retry');
  });
});

async function undoNotCounted(status: number) {
  const data: TxData = {
    month: '2099-01',
    to_review: [],
    groups: [],
    not_counted: [{ transaction_id: 'nc-1', date: '2099-01-05', description: 'Skipped nc-1', account: 'Main card', amount: '-12.00', currency: 'UAH', note: 'gift' }],
  };
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
    if ((init?.method ?? 'GET') !== 'GET') return Promise.resolve(refuse(status));
    if (url.startsWith('/api/categories')) return Promise.resolve(json({ categories: [] }));
    if (url.startsWith('/api/transactions')) return Promise.resolve(json(data));
    return Promise.reject(new Error('unexpected url ' + url));
  });
  show(<TransactionsScreen />);
  const row = (await screen.findByText('Skipped nc-1')).closest('tr') as HTMLElement;
  await userEvent.click(within(row).getByRole('button', { name: 'Undo' }));
}

describe('MF-53/T3 Undo in "Not counted"', () => {
  it('3: refused with 409 shows the API text and keeps Undo', async () => {
    await undoNotCounted(409);
    await expectToast(COPY, 'Undo failed, try again', 'Undo');
  });

  it('5: failed with 500 keeps the old text', async () => {
    await undoNotCounted(500);
    await expectToast('Undo failed, try again', 'mock failure', 'Undo');
  });
});

// saves a cash correction, then presses Undo in the toast
async function undoCash(status: number) {
  let balance = '1250.00';
  const accounts = (): AccountsData => ({
    total: { amount: balance, currency: 'UAH', rates: [], by_kind: [{ kind: 'cash', amount: balance }], left_out: [] },
    accounts: [{ id: 'cash-1', name: 'Cash', kind: 'cash', owner: 'Alex', currency: 'UAH', balance, balance_uah: balance, available: null, read_at: null, stale: false }],
  });
  const made: CashEdit = { id: 'ce-1', date: '2099-01-05', kind: 'correction', difference: '-300.00', counted: '950.00', category: null, subcategory: null, created_at: '2099-01-05T10:00:00' };
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url === '/api/bank-load') return Promise.resolve(noBank());
    const method = init?.method ?? 'GET';
    if (method === 'DELETE') return Promise.resolve(refuse(status));
    if (method === 'POST') {
      balance = made.counted;
      return Promise.resolve(json(made, 201));
    }
    if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
    if (url.startsWith('/api/accounts')) return Promise.resolve(json(accounts()));
    if (url.startsWith('/api/transfers') || url.startsWith('/api/cash-edits')) return Promise.resolve(json([]));
    if (url.startsWith('/api/categories')) return Promise.resolve(json({ categories: [] }));
    return Promise.reject(new Error('unexpected url ' + url));
  });
  show(<AccountsScreen />);
  await userEvent.click(await screen.findByRole('button', { name: 'Edit cash in hand' }));
  const field = screen.getByLabelText('I have now, UAH');
  await userEvent.clear(field);
  await userEvent.type(field, '950');
  await userEvent.click(screen.getByRole('radio', { name: 'Correction' }));
  await userEvent.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Cash saved'));
  await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }));
}

describe('MF-53/T3 Undo of a cash edit', () => {
  it('4: refused with 409 shows the API text and keeps Undo', async () => {
    await undoCash(409);
    await expectToast(COPY, 'Undo failed, try again', 'Undo');
  });

  it('5: failed with 500 keeps the old text', async () => {
    await undoCash(500);
    await expectToast('Undo failed, try again', 'mock failure', 'Undo');
  });
});
