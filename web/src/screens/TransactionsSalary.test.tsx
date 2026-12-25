import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { RulingChange, TransactionsScreen as TxData, TxRow } from '../api';
import { ANSWERED, flat, json, salaryOf, startOption, stubMedia, stubSalaryApi, topDialog, type Stub } from '../test/salary';
import { pickOption } from '../test/select';
import { TransactionsScreen } from './Transactions';

// MF-52/T3, behaviour 6, 7, 9 and 10. Made-up data only.

beforeEach(() => {
  localStorage.clear();
  stubMedia(false);
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

const KEYS = ['meta', 'transactions', 'cycle', 'months', 'plan', 'accounts', 'salary', 'transaction-history'];
const MONTH_LINE = 'Salary for February 2099';

const row = (id: string, over: Partial<TxRow> = {}): TxRow => ({
  transaction_id: id, part: 0, date: '2099-01-29', description: 'Row ' + id, account: 'Dollar card',
  category: 'Income', subcategory: 'Salary', amount: '1000.00', currency: 'USD', amount_uah: null,
  mcc: null, editable: true, ruled: false, salary: true, ...over,
});

const data = (rows: TxRow[]): TxData => ({
  month: '2099-02', not_counted: [], to_review: [],
  groups: [{ category: 'Income', subcategory: 'Salary', count: rows.length, total: '1000.00', rows }],
});

function mount(rows: TxRow[] = [row('s1')], opts: Stub = {}) {
  const api = stubSalaryApi({ salary: ANSWERED, transactions: data(rows), ...opts });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/transactions']}>
        <TransactionsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const stale = () => invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] } | undefined)?.queryKey?.[0]);
  return { ...api, stale, forget: () => invalidate.mockClear() };
}

const open = async (id = 's1') => userEvent.click(await screen.findByText('Row ' + id));

async function openForm(): Promise<HTMLElement> {
  await open();
  await userEvent.click(await screen.findByRole('button', { name: 'Change month' }));
  await screen.findByText('February starts on 29 Jan');
  return topDialog();
}

async function changeToFirst(): Promise<void> {
  const form = await openForm();
  await userEvent.click(startOption(form, '1 Feb'));
  const save = () => within(topDialog()).getByRole('button', { name: 'Save' });
  await waitFor(() => expect(save()).toBeEnabled());
  await userEvent.click(save());
}

async function removeMonth(): Promise<void> {
  const form = await openForm();
  await userEvent.click(within(form).getByRole('button', { name: 'Remove month' }));
  const remove = await screen.findByRole('button', { name: 'Remove' });
  await waitFor(() => expect(remove).toBeEnabled());
  await userEvent.click(remove);
}

describe('a salary row', () => {
  it('the editor shows its month and start and a button to change them', async () => {
    mount();
    await open();
    expect(await screen.findByText(MONTH_LINE)).toBeInTheDocument();
    expect(screen.getByText('Counts from 29 Jan, the day it came')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Change month' })).toBeInTheDocument();
    expect(screen.getByLabelText('Subcategory')).toBeInTheDocument();
  });

  it('a start that is not the day it came is shown without those words', async () => {
    mount([row('s1')], { salary: salaryOf({ month: '2099-02', start: '2099-02-01' }) });
    await open();
    expect(await screen.findByText('Counts from 1 Feb')).toBeInTheDocument();
  });

  it('opens when it is not editable, with no category controls', async () => {
    mount([row('s1', { editable: false })]);
    await open();
    expect(await screen.findByText(MONTH_LINE)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Change month' })).toBeInTheDocument();
    expect(screen.queryByLabelText('Subcategory')).toBeNull();
    expect(screen.queryByRole('button', { name: "Don't count" })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull();
  });

  it('a row that is not a salary has no month line, next to one that has', async () => {
    const { calls } = mount([row('s1'), row('tx-2', { salary: false })]);
    await open('s1');
    expect(await screen.findByText(MONTH_LINE)).toBeInTheDocument();
    await userEvent.click(within(topDialog()).getByRole('button', { name: 'Cancel' }));
    await open('tx-2');
    await screen.findByLabelText('Subcategory');
    expect(screen.queryByRole('button', { name: 'Change month' })).toBeNull();
    expect(calls.some((c) => c.url.startsWith('/api/salaries/tx-2'))).toBe(false);
  });

  it('"Change month" opens the form with "Remove month"', async () => {
    mount();
    const form = await openForm();
    expect(within(form).getByLabelText('Month')).toHaveTextContent('February 2099');
    expect(within(form).getByRole('button', { name: 'Remove month' })).toBeInTheDocument();
  });

  it('a change shows one toast and makes the lists stale', async () => {
    const { stale } = mount();
    await changeToFirst();
    expect(await screen.findByRole('status')).toHaveTextContent('February, from 1 Feb');
    expect(screen.getAllByRole('status')).toHaveLength(1);
    await waitFor(() => expect(stale()).toEqual(expect.arrayContaining(KEYS)));
  });

  it('Undo of a change puts the answer before back', async () => {
    const { writes, stale, forget } = mount();
    await changeToFirst();
    const toast = await screen.findByRole('status');
    await waitFor(() => expect(stale()).toEqual(expect.arrayContaining(KEYS)));
    forget();
    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()[1]).toEqual({ url: '/api/salaries/s1/month', method: 'PUT', body: { month: '2099-02', start: '2099-01-29' } });
    await waitFor(() => expect(stale()).toEqual(expect.arrayContaining(KEYS)));
  });

  it('a removal says the salary waits, and Undo puts the month back', async () => {
    const { writes } = mount();
    await removeMonth();
    const toast = await screen.findByRole('status');
    expect(toast).toHaveTextContent('The salary waits for a month again');
    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes().map((c) => c.method)).toEqual(['DELETE', 'PUT']));
    expect(writes()[1].body).toEqual({ month: '2099-02', start: '2099-01-29' });
  });

  it('a refused Undo shows the reason in the toast', async () => {
    mount([row('s1')], { put: () => json({ detail: "this month can't be chosen" }, 400) });
    await removeMonth();
    await userEvent.click(within(await screen.findByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent("Undo failed: this month can't be chosen"));
  });

  it('a month toast takes the place of a category toast', async () => {
    mount();
    await open();
    await screen.findByRole('button', { name: 'Change month' });
    await pickOption(userEvent, screen.getByLabelText('Subcategory'), 'Bonus');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Category saved');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await changeToFirst();
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('February, from 1 Feb'));
    expect(screen.getAllByRole('status')).toHaveLength(1);
  });
});

describe('a refused removal, Cancel and the pencil', () => {
  it('a refused removal keeps the dialog with the reason, makes nothing stale and turns Remove on again', async () => {
    const { writes, stale, forget } = mount([row('s1')], { del: () => json({ detail: 'the build refuses it' }, 409) });
    const form = await openForm();
    await userEvent.click(within(form).getByRole('button', { name: 'Remove month' }));
    const remove = () => screen.getByRole('button', { name: 'Remove' });
    await waitFor(() => expect(remove()).toBeEnabled());
    forget();
    await userEvent.click(remove());
    expect(await within(topDialog()).findByRole('alert')).toHaveTextContent('the build refuses it');
    expect(screen.getByText('Remove the month of this salary?')).toBeInTheDocument();
    await waitFor(() => expect(remove()).toBeEnabled());
    expect(writes()).toHaveLength(1);
    expect(stale()).toEqual([]);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('Cancel in the form opened from the editor goes back to the editor', async () => {
    const { writes } = mount();
    const form = await openForm();
    await userEvent.click(within(form).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Remove month' })).toBeNull());
    expect(screen.getByText(MONTH_LINE)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Change month' })).toBeInTheDocument();
    expect(writes()).toEqual([]);
  });

  it('a salary row that is not editable has the pencil button, and it opens the editor', async () => {
    mount([row('s1', { editable: false })]);
    const tr = (await screen.findByText('Row s1')).closest('tr') as HTMLElement;
    const pencil = tr.querySelector('button.tx-edit-btn');
    expect(pencil).not.toBeNull();
    await userEvent.click(pencil as HTMLElement);
    expect(await screen.findByText(MONTH_LINE)).toBeInTheDocument();
  });
});

const change = (seq: number, old: RulingChange['old'], next: RulingChange['new']): RulingChange => ({
  seq, transaction_id: 's1', old, new: next, source: 'app', created_at: '2099-01-30T10:00:00',
});
const ANSWER = { budget_month: '2099-02', start: '2099-01-29' };
const TEXT = '2099-02, from 2099-01-29';

async function historyLine(c: RulingChange): Promise<string> {
  mount([row('s1')], { history: [c] });
  await open();
  const stamp = await screen.findByText('2099-01-30 10:00');
  return flat(stamp.closest('.tx-history-line') as Element).trim();
}

describe('the history of a month answer', () => {
  it('a first answer: "No month", then the month and the day', async () => {
    expect(await historyLine(change(1, null, ANSWER))).toBe('2099-01-30 10:00 No month ' + TEXT);
  });

  it('a removal: the month and the day, then "No month"', async () => {
    expect(await historyLine(change(2, ANSWER, null))).toBe('2099-01-30 10:00 ' + TEXT + ' No month');
  });

  it('a change shows both answers', async () => {
    expect(await historyLine(change(3, ANSWER, { budget_month: '2099-02', start: '2099-02-01' })))
      .toBe('2099-01-30 10:00 ' + TEXT + ' 2099-02, from 2099-02-01');
  });
});
