import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta, TransactionsScreen as TxData, TxRow } from '../api';
import metaMock from '../mocks/meta.json';
import { PlanScreen } from './Plan';
import { TransactionsScreen } from './Transactions';

// MF-38/T8 review findings 2-6 and 9. Mock data only.
const META = metaMock as unknown as Meta;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const row = (id: string, over: Partial<TxRow> = {}): TxRow => ({
  transaction_id: id, part: 0, date: '2099-01-02', description: 'Row ' + id, account: 'Main card',
  category: 'Food', subcategory: 'Groceries', amount: '-120.50', currency: 'UAH', amount_uah: null,
  mcc: null, editable: true, ruled: true, salary: false, ...over,
});
const TX: TxData = {
  month: '2099-01', not_counted: [], to_review: [],
  groups: [{ category: 'Food', subcategory: 'Groceries', count: 2, total: '-241.00', rows: [row('tx-1'), row('tx-2', { editable: false })] }],
};
const CATS = { categories: [{ category: 'Food', subcategories: [null, 'Groceries'] }] };
const cell = (month: string, amount: string) => ({ month, amount, currency: 'UAH' });
const PLAN = {
  months: ['2099-01', '2099-02'],
  categories: [{ category: 'Food', cells: [cell('2099-01', '1000.00'), cell('2099-02', '1100.00')], subcategories: [
    { subcategory: 'Groceries', cells: [cell('2099-01', '800.00'), cell('2099-02', '850.00')] },
  ] }],
  total: [cell('2099-01', '1000.00'), cell('2099-02', '1100.00')],
  income: [],
  income_total: [],
  left: [],
  open_month: '2099-01',
};
function stub() {
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith('/api/meta')) return Promise.resolve(json(META));
    if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
    if (/^\/api\/transactions\/[^/]+\/history/.test(url)) return Promise.resolve(json([]));
    if (url.startsWith('/api/transactions')) return Promise.resolve(json(TX));
    if (url.startsWith('/api/plan')) return Promise.resolve(json(PLAN));
    return Promise.resolve(json({}));
  }));
}
function mount(ui: ReactElement, path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(['meta'], META);
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></QueryClientProvider>);
}
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({ matches: false, media: '', onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }));
});

const planGrid = () => screen.findByRole('region', { name: 'Plan ahead' });
async function expandFood(): Promise<HTMLElement> {
  const g = await planGrid();
  await userEvent.click(within(g).getByRole('button', { name: /Food/ }));
  return g;
}
const trigger = (g: HTMLElement, month: string) => within(g).getByRole('button', { name: 'Edit Groceries, ' + month });
async function openPlanEditor(): Promise<HTMLElement> {
  const g = await expandFood();
  await userEvent.click(trigger(g, '2099-01'));
  return g;
}

describe('review 2: read-only rows are not focusable dead buttons', () => {
  it('R2: a row with editable=false has no tabindex and no role button; an editable row keeps both', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    const ro = (await screen.findByText('Row tx-2')).closest('tr') as HTMLElement;
    const rw = screen.getByText('Row tx-1').closest('tr') as HTMLElement;
    expect(rw.getAttribute('tabindex')).toBe('0');
    expect(ro.getAttribute('tabindex')).toBeNull();
    expect(ro.getAttribute('role')).toBeNull();
  });
});

describe('review 3: Esc closes the Transactions editor from the row', () => {
  it('R3: open with Enter on the row, Esc with focus still on the row closes the editor', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    const tr = (await screen.findByText('Row tx-1')).closest('tr') as HTMLElement;
    tr.focus();
    await userEvent.keyboard('{Enter}');
    await screen.findByRole('button', { name: 'Save' });
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Save' })).toBeNull());
  });
});

describe('review 4: the scope radiogroup is one tab stop with arrow keys', () => {
  it('R4: the checked radio has tabindex 0, the other -1; ArrowRight and ArrowLeft move the choice', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await openPlanEditor();
    const [a, b] = within(screen.getByRole('radiogroup')).getAllByRole('radio');
    expect(a.getAttribute('tabindex')).toBe('0');
    expect(b.getAttribute('tabindex')).toBe('-1');
    a.focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(b).toHaveAttribute('aria-checked', 'true');
    expect(b.getAttribute('tabindex')).toBe('0');
    await userEvent.keyboard('{ArrowLeft}');
    expect(a).toHaveAttribute('aria-checked', 'true');
  });
});

describe('review 5: the Plan popover dismisses and is the only one open', () => {
  it('R5a: clicking the trigger again closes it', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    const g = await openPlanEditor();
    await userEvent.click(trigger(g, '2099-01'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('R5b: Esc with focus on the trigger closes it', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    const g = await openPlanEditor();
    trigger(g, '2099-01').focus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('R5c: a click outside closes it, a click inside does not', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await openPlanEditor();
    await userEvent.click(screen.getByRole('dialog'));
    expect(screen.queryByRole('dialog')).not.toBeNull();
    await userEvent.click(document.body);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('R5d: opening a second cell leaves exactly one dialog, the second', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    const g = await openPlanEditor();
    await userEvent.click(trigger(g, '2099-02'));
    const dialogs = screen.queryAllByRole('dialog');
    expect(dialogs).toHaveLength(1);
    expect(dialogs[0].getAttribute('aria-label')).toContain('2099-02');
  });
});

describe('review 6: the popover is re-placed when its content grows', () => {
  it('R6: the open panel is observed by a ResizeObserver', async () => {
    const seen: Element[] = [];
    vi.stubGlobal('ResizeObserver', class { constructor(_cb: () => void) { void _cb; } observe(el: Element) { seen.push(el); } unobserve() { return undefined; } disconnect() { return undefined; } });
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await openPlanEditor();
    expect(seen).toContain(screen.getByRole('dialog'));
  });
});

describe('review 9: the kit .field class is only ever on inputs', () => {
  it('R9: in the Transactions editor every element with class field is an input', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    await userEvent.click(await screen.findByText('Row tx-1'));
    const root = (await screen.findByRole('dialog', { name: 'Change category' })) as HTMLElement;
    const bad = Array.from(root.querySelectorAll('.field')).filter((e) => e.tagName !== 'INPUT').map((e) => e.tagName);
    expect(bad).toEqual([]);
  });
});
