import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { TransactionsScreen as TxData, TxRow } from '../api';
import cycleMock from '../mocks/cycle.json';
import { ANSWERED, json, REMOVAL, stubMedia, stubSalaryApi, topDialog, waiting, type Stub } from '../test/salary';
import { ThisCycleScreen } from './ThisCycle';
import { TransactionsScreen } from './Transactions';

// MF-52/T3 review findings. Made-up data only.

beforeEach(() => {
  localStorage.clear();
  stubMedia(false);
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

const row = (id: string): TxRow => ({
  transaction_id: id, part: 0, date: '2099-01-29', description: 'Row ' + id, account: 'Dollar card',
  category: 'Income', subcategory: 'Salary', amount: '1000.00', currency: 'USD', amount_uah: null,
  mcc: null, editable: true, ruled: false, salary: true,
});

const data = (rows: TxRow[]): TxData => ({
  month: '2099-02', not_counted: [], to_review: [],
  groups: [{ category: 'Income', subcategory: 'Salary', count: rows.length, total: '1000.00', rows }],
});

function mount(ui: React.ReactElement, path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const button = (name: string) => screen.findByRole('button', { name });
const inTopDialog = () => topDialog().contains(document.activeElement);

describe('focus stays in the dialog', () => {
  it('row editor, "Change month", "Remove month" and both ways back', async () => {
    stubSalaryApi({ salary: ANSWERED, transactions: data([row('s1')]) });
    mount(<TransactionsScreen />);
    await userEvent.click(await screen.findByText('Row s1'));
    await userEvent.click(await button('Change month'));
    await userEvent.click(await button('Remove month'));
    await screen.findByText('Remove the month of this salary?');
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus();
    expect(inTopDialog()).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await within(topDialog()).findByLabelText('Month');
    expect(inTopDialog()).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await button('Change month');
    expect(inTopDialog()).toBe(true);
  });
});

describe('a row that left the list', () => {
  it('does not open its editor by itself when Undo brings it back', async () => {
    let rows = [row('s1'), row('tx-2')];
    stubSalaryApi({
      salary: ANSWERED,
      get transactions() { return data(rows); },
      del: () => { rows = [row('tx-2')]; return json(REMOVAL); },
      put: () => { rows = [row('s1'), row('tx-2')]; return undefined; },
    } as Stub);
    mount(<TransactionsScreen />);
    await userEvent.click(await screen.findByText('Row s1'));
    await userEvent.click(await button('Change month'));
    await userEvent.click(await button('Remove month'));
    const remove = await button('Remove');
    await waitFor(() => expect(remove).toBeEnabled());
    await userEvent.click(remove);
    await waitFor(() => expect(screen.queryByText('Row s1')).toBeNull());
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.queryAllByText('Row s1')).not.toEqual([]));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('shows the open month when its month went away with it, and stays closed after Undo', async () => {
    let gone = false;
    stubSalaryApi({
      salary: ANSWERED,
      get meta() { return { open_month: '2099-01', months: gone ? ['2099-01'] : ['2099-02', '2099-01'] }; },
      del: () => { gone = true; return json(REMOVAL); },
      put: () => { gone = false; return undefined; },
    } as Stub);
    const stubbed = globalThis.fetch;
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), 'http://app.test');
      if (url.pathname !== '/api/transactions') return stubbed(input, init);
      if (url.searchParams.get('month') === '2099-01') return Promise.resolve(json({ ...data([row('tx-2')]), month: '2099-01' }));
      return Promise.resolve(gone ? json({ detail: 'no such month' }, 404) : json(data([row('s1')])));
    });
    mount(<TransactionsScreen />, '/?month=2099-02');
    await userEvent.click(await screen.findByText('Row s1'));
    await userEvent.click(await button('Change month'));
    await userEvent.click(await button('Remove month'));
    const remove = await button('Remove');
    await waitFor(() => expect(remove).toBeEnabled());
    await userEvent.click(remove);
    expect(await screen.findByText('Row tx-2')).toBeVisible();
    await userEvent.click(within(screen.getByRole('status')).getByRole('button', { name: 'Undo' }));
    expect(await screen.findByText('Row s1')).toBeVisible();
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

async function answerCard(): Promise<void> {
  await userEvent.click(await button('Choose month'));
  const save = await button('Save');
  await waitFor(() => expect(save).toBeEnabled());
  await userEvent.click(save);
}

const meta = { waiting_salaries: [waiting('s1')] };

describe('the toast on This cycle stays', () => {
  it('when the first cycle appears after the save', async () => {
    let answered = false;
    stubSalaryApi({
      meta,
      cycle: () => (answered ? json(cycleMock) : json({ detail: 'no open cycle' }, 404)),
      put: () => { answered = true; return undefined; },
    });
    mount(<ThisCycleScreen />);
    await answerCard();
    await screen.findByRole('heading', { level: 1 });
    await waitFor(() => expect(screen.queryByText('Nothing here yet')).toBeNull());
    expect(screen.getByRole('status')).toHaveTextContent('February, from 29 Jan');
  });

  it('when the currency changes', async () => {
    stubSalaryApi({ meta });
    mount(<ThisCycleScreen />);
    await screen.findByRole('heading', { level: 1 });
    await answerCard();
    await screen.findByRole('status');
    await userEvent.click(screen.getByRole('button', { name: '$ USD' }));
    await screen.findByRole('heading', { level: 1 });
    expect(screen.getByRole('status')).toHaveTextContent('February, from 29 Jan');
  });
});
