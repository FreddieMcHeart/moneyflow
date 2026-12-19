import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CycleScreen, Meta, TransactionsScreen as TxData, TxRow } from './api';
import cycleMock from './mocks/cycle.json';
import metaMock from './mocks/meta.json';
import { Sidebar } from './shell/Sidebar';
import { PlanScreen } from './screens/Plan';
import { ToReviewPanel } from './screens/cyclePanels';
import { TransactionsScreen } from './screens/Transactions';
import { pickOption } from './test/select';

// MF-38/T7c (red): render rows. Mock data only.
const META = metaMock as unknown as Meta;
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const row = (id: string, over: Partial<TxRow> = {}): TxRow => ({
  transaction_id: id, part: 0, date: '2099-01-02', description: 'Row ' + id, account: 'Main card',
  category: 'Food', subcategory: 'Groceries', amount: '-120.50', currency: 'UAH', amount_uah: null,
  mcc: null, editable: true, ruled: false, ...over,
});
const TX: TxData = {
  month: '2099-01', to_review: [],
  groups: [{ category: 'Food', subcategory: 'Groceries', count: 2, total: '-241.00', rows: [row('tx-1'), row('tx-2', { ruled: true })] }],
};
const CATS = { categories: [{ category: 'Food', subcategories: [null, 'Bakery', 'Groceries'] }, { category: 'Fun', subcategories: ['Cinema'] }] };
const cell = (month: string, amount: string) => ({ month, amount, currency: 'UAH' });
const PLAN = {
  months: ['2099-01', '2099-02'],
  categories: [{ category: 'Food', cells: [cell('2099-01', '1000.00'), cell('2099-02', '1100.00')], subcategories: [{ subcategory: 'Groceries', cells: [cell('2099-01', '800.00'), cell('2099-02', '850.00')] }] }],
  total: [cell('2099-01', '1000.00'), cell('2099-02', '1100.00')],
  open_month: '2099-01',
};

function stub() {
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith('/api/meta')) return Promise.resolve(json(META));
    if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
    if (/^\/api\/transactions\/[^/]+\/history/.test(url)) return Promise.resolve(json([]));
    if (/^\/api\/transactions\/[^/]+\/category/.test(url)) return Promise.resolve(json({}));
    if (url.startsWith('/api/transactions')) return Promise.resolve(json(TX));
    if (url.startsWith('/api/plan')) return Promise.resolve(json(PLAN));
    return Promise.resolve(json({}));
  }));
}
function mount(ui: ReactElement, path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(['meta'], META);
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></QueryClientProvider>);
}
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({ matches: false, media: '', onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }));
});

async function openAddLine() {
  stub();
  mount(<PlanScreen />, '/plan');
  await userEvent.click(await screen.findByRole('button', { name: 'Add a plan line' }));
}
const hasClasses = (el: HTMLElement, ...c: string[]) => c.every((x) => el.classList.contains(x));

describe('C9: Plan add-line buttons are kit buttons', () => {
  it('C9: the open button is .btn.btn-secondary', async () => {
    stub();
    mount(<PlanScreen />, '/plan');
    const b = await screen.findByRole('button', { name: 'Add a plan line' });
    expect(hasClasses(b, 'btn', 'btn-secondary')).toBe(true);
  });
  it('C9: Save is .btn.btn-primary and Cancel is .btn.btn-ghost', async () => {
    await openAddLine();
    expect(hasClasses(screen.getByRole('button', { name: 'Save' }), 'btn', 'btn-primary')).toBe(true);
    expect(hasClasses(screen.getByRole('button', { name: 'Cancel' }), 'btn', 'btn-ghost')).toBe(true);
  });
});

describe('6b: number input with a currency suffix', () => {
  it('6b: the add-line Amount input sits in a .field-suffix that also holds the UAH suffix', async () => {
    await openAddLine();
    const wrap = screen.getByLabelText('Amount').closest('.field-suffix') as HTMLElement | null;
    expect(wrap).not.toBeNull();
    expect(within(wrap as HTMLElement).getByText('UAH')).toHaveClass('field-suffix-unit');
  });
});

describe('6a: accent count badge', () => {
  it('6a: the open Sidebar Transactions count carries chip-count-accent', () => {
    mount(<Sidebar toReviewCount={3} />);
    const badge = screen.getByText('3');
    expect(badge).toHaveClass('chip-count-accent');
  });
});

async function openEditor() {
  stub();
  localStorage.setItem('mf-write-token', 'tok-1');
  mount(<TransactionsScreen />, '/transactions');
  const r = (await screen.findByText('Row tx-1')).closest('tr') as HTMLElement;
  await userEvent.click(within(r).getByRole('button', { name: 'Edit category' }));
  return r;
}

describe('6c: Change category editor is the kit modal', () => {
  it('6c: a dialog named "Change category" with a title, Cancel and Save, over a .modal-backdrop', async () => {
    await openEditor();
    const dlg = await screen.findByRole('dialog', { name: 'Change category' });
    expect(within(dlg).getByRole('heading', { name: 'Change category' })).toBeInTheDocument();
    expect(within(dlg).getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(within(dlg).getByRole('button', { name: 'Save' })).toBeInTheDocument();
    expect(dlg.closest('.modal-backdrop') ?? dlg.parentElement?.classList.contains('modal-backdrop')).toBeTruthy();
  });
});

describe('6d: "Category saved" toast with Undo', () => {
  it('6d: after Save a status toast says "Category saved" and holds an Undo button', async () => {
    await openEditor();
    const dlg = await screen.findByRole('dialog', { name: 'Change category' });
    await pickOption(userEvent, within(dlg).getByLabelText('Category'), 'Fun');
    await userEvent.click(within(dlg).getByRole('button', { name: 'Save' }));
    const toast = await screen.findByRole('status');
    expect(toast).toHaveTextContent('Category saved');
    expect(within(toast).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
  });
  it('6d: the editor of an already ruled row has no bare Undo button any more', async () => {
    stub();
    localStorage.setItem('mf-write-token', 'tok-1');
    mount(<TransactionsScreen />, '/transactions');
    const r = (await screen.findByText('Row tx-2')).closest('tr') as HTMLElement;
    await userEvent.click(within(r).getByRole('button', { name: 'Edit category' }));
    await waitFor(() => expect(screen.getByLabelText('Subcategory')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: 'Undo' })).toBeNull();
  });
});

describe('6e: selected table row', () => {
  it('6e: the row whose editor is open has class is-selected', async () => {
    const r = await openEditor();
    await screen.findByLabelText('Subcategory');
    expect(r).toHaveClass('is-selected');
  });
});

describe('6f: To review empty state on This cycle', () => {
  it('6f: an empty to_review shows the kit empty state', () => {
    const data = { ...(cycleMock as unknown as CycleScreen), to_review: [] } as CycleScreen;
    const { container } = render(<MemoryRouter><ToReviewPanel data={data} view="UAH" /></MemoryRouter>);
    const empty = container.querySelector('.empty-state') as HTMLElement | null;
    expect(empty).not.toBeNull();
    expect(within(empty as HTMLElement).getByText('Nothing to review')).toBeInTheDocument();
    expect(within(empty as HTMLElement).getByText('Every transaction this cycle has a category.')).toBeInTheDocument();
  });
});
