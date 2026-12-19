import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta, TransactionsScreen as TxData, TxRow } from '../api';
import { DataTable } from '../components/DataTable';
import metaMock from '../mocks/meta.json';
import { CategoriesScreen } from './Categories';
import { PlanScreen } from './Plan';
import { TransactionsScreen } from './Transactions';

// MF-38/T8 red tests, render rows. Mock data only. The T6 class names (btn, btn-secondary, btn-ghost,
// btn-icon) come from another task: only the class names are asserted here.

const META = metaMock as unknown as Meta;
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

const row = (id: string, over: Partial<TxRow> = {}): TxRow => ({
  transaction_id: id, part: 0, date: '2099-01-02', description: 'Row ' + id, account: 'Main card',
  category: 'Food', subcategory: 'Groceries', amount: '-120.50', currency: 'UAH', amount_uah: null,
  mcc: null, editable: true, ruled: true, ...over,
});
const TX: TxData = {
  month: '2099-01',
  to_review: [],
  groups: [{ category: 'Food', subcategory: 'Groceries', count: 1, total: '-120.50', rows: [row('tx-1')] }],
};
const CATS = {
  categories: [
    { category: 'Food', subcategories: [null, 'Bakery', 'Groceries'] },
    { category: 'Rent', subcategories: [] },
  ],
};
const cell = (month: string, amount: string) => ({ month, amount, currency: 'UAH' });
const PLAN = {
  months: ['2099-01', '2099-02'],
  categories: [
    { category: 'Food', cells: [cell('2099-01', '1000.00'), cell('2099-02', '1100.00')], subcategories: [
      { subcategory: 'Groceries', cells: [cell('2099-01', '800.00'), cell('2099-02', '850.00')] },
    ] },
  ],
  total: [cell('2099-01', '1000.00'), cell('2099-02', '1100.00')],
  open_month: '2099-01',
};

function stub(over: { plan?: unknown; fail?: boolean } = {}) {
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (over.fail) return Promise.resolve(json({ detail: 'down' }, 503));
    if (url.startsWith('/api/meta')) return Promise.resolve(json(META));
    if (url.startsWith('/api/categories')) return Promise.resolve(json(CATS));
    if (/^\/api\/transactions\/[^/]+\/history/.test(url)) return Promise.resolve(json([]));
    if (url.startsWith('/api/transactions')) return Promise.resolve(json(TX));
    if (url.startsWith('/api/plan')) return Promise.resolve(json(over.plan ?? PLAN));
    return Promise.resolve(json({}));
  }));
}

function mount(ui: ReactElement, path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(['meta'], META);
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({
    matches: false, media: '', onchange: null,
    addEventListener: () => undefined, removeEventListener: () => undefined,
    addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false,
  }));
});

const noField = (scope: HTMLElement | Document = document): string[] =>
  Array.from(scope.querySelectorAll('input'))
    .filter((i) => i.type !== 'checkbox' && i.type !== 'color' && !i.classList.contains('field'))
    .map((i) => i.type + ':' + (i.getAttribute('aria-label') ?? i.className ?? ''));
const TOK = () => localStorage.setItem('mf-write-token', 'tok-1');
const planGrid = () => screen.findByRole('region', { name: 'Plan ahead' });
async function openPlanEditor(): Promise<HTMLElement> {
  const g = await planGrid();
  await userEvent.click(within(g).getByRole('button', { name: /Food/ }));
  await userEvent.click(within(g).getByRole('button', { name: 'Edit Groceries, 2099-01' }));
  return g;
}
const classes = (el: Element) => Array.from(el.classList);

async function openTxEditor(): Promise<HTMLElement> {
  await userEvent.click(await screen.findByText('Row tx-1'));
  const save = await screen.findByRole('button', { name: 'Save' });
  let el = save.parentElement;
  while (el && within(el).queryByLabelText('Subcategory') === null) el = el.parentElement;
  return el as HTMLElement;
}

describe('C4: every text/number/password/search input takes .field', () => {
  it('C4: the Transactions toolbar search input has class field', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    await screen.findByText('Row tx-1');
    expect(noField(screen.getByRole('search'))).toEqual([]);
  });

  it('C4: the TransactionEditor write-token input has class field', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    const editor = await openTxEditor();
    expect(within(editor).getByLabelText('Write token')).toBeInTheDocument();
    expect(noField(editor)).toEqual([]);
  });

  it('C4: the Plan editor amount and token inputs have class field', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await openPlanEditor();
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
    expect(screen.getByLabelText(/^Amount for Groceries/)).toBeInTheDocument();
    expect(noField()).toEqual([]);
  });

  it('C4: the Plan add-line card inputs have class field', async () => {
    stub();
    TOK();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await userEvent.click(within(await planGrid()).getByRole('button', { name: 'Add a plan line' }));
    expect(await screen.findByLabelText('Amount')).toBeInTheDocument();
    expect(noField()).toEqual([]);
  });

  it('C4: the Categories add-category, rename and token inputs have class field', async () => {
    stub();
    TOK();
    mount(<CategoriesScreen />, '/categories');
    await userEvent.click(await screen.findByRole('button', { name: 'Add category' }));
    expect(await screen.findByLabelText('New category')).toBeInTheDocument();
    expect(noField()).toEqual([]);
  });

  it('C4: the Categories write-token input has class field', async () => {
    stub();
    mount(<CategoriesScreen />, '/categories');
    expect(await screen.findByLabelText('Write token')).toBeInTheDocument();
    expect(noField()).toEqual([]);
  });

  it('C4: the Categories rename input has class field', async () => {
    stub();
    TOK();
    mount(<CategoriesScreen />, '/categories');
    await userEvent.click(await screen.findByRole('button', { name: 'Rename Food' }));
    expect(await screen.findByLabelText('New name of Food')).toBeInTheDocument();
    expect(noField()).toEqual([]);
  });
});

describe('V7, V8, V9, C14: buttons carry the T6 classes', () => {
  it('V7: Keep token in the Transactions editor is btn-secondary', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    await openTxEditor();
    expect(classes(screen.getByRole('button', { name: 'Keep token' }))).toContain('btn-secondary');
  });

  it('V7: Keep token on Categories is btn-secondary', async () => {
    stub();
    mount(<CategoriesScreen />, '/categories');
    expect(classes(await screen.findByRole('button', { name: 'Keep token' }))).toContain('btn-secondary');
  });

  it('V7: Keep token in the Plan editor is btn-secondary', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await openPlanEditor();
    expect(classes(await screen.findByRole('button', { name: 'Keep token' }))).toContain('btn-secondary');
  });

  it('V8: Add category is a primary button (class btn)', async () => {
    stub();
    TOK();
    mount(<CategoriesScreen />, '/categories');
    expect(classes(await screen.findByRole('button', { name: 'Add category' }))).toContain('btn');
  });

  it('V9: the rename pencil is an icon button (btn-icon)', async () => {
    stub();
    TOK();
    mount(<CategoriesScreen />, '/categories');
    expect(classes(await screen.findByRole('button', { name: 'Rename Food' }))).toContain('btn-icon');
  });

  it('C14: the Transactions row pencil "Edit category" is an icon button (btn-icon)', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    await screen.findByText('Row tx-1');
    expect(classes(screen.getByRole('button', { name: 'Edit category' }))).toContain('btn-icon');
  });

  it('C14: 0 classless buttons in Categories', async () => {
    stub();
    mount(<CategoriesScreen />, '/categories');
    await screen.findByRole('button', { name: 'Keep token' });
    const bare = screen.getAllByRole('button').filter((b) => b.classList.length === 0).map((b) => b.textContent || b.getAttribute('aria-label'));
    expect(bare).toEqual([]);
  });

  it('C14: the QueryState Retry button has a class', async () => {
    stub({ fail: true });
    mount(<CategoriesScreen />, '/categories');
    const retry = await screen.findByRole('button', { name: 'Retry' });
    expect(classes(retry).length).toBeGreaterThan(0);
  });
});

describe('C8: a clickable DataTable row is reachable by keyboard', () => {
  const cols = [{ key: 'a', label: 'A' }];

  it('C8: a clickable row has tabindex 0 and role button', () => {
    render(<DataTable columns={cols} rows={[{ a: 'one' }]} onRowClick={() => undefined} />);
    const tr = screen.getByText('one').closest('tr') as HTMLElement;
    expect(tr.getAttribute('tabindex')).toBe('0');
    expect(tr.getAttribute('role')).toBe('button');
  });

  it('C8: Enter and Space on a focused clickable row call the handler with its index', async () => {
    const onRowClick = vi.fn();
    render(<DataTable columns={cols} rows={[{ a: 'one' }, { a: 'two' }]} onRowClick={onRowClick} />);
    const tr = screen.getByText('two').closest('tr') as HTMLElement;
    tr.focus();
    await userEvent.keyboard('{Enter}');
    await userEvent.keyboard(' ');
    expect(onRowClick.mock.calls).toEqual([[1], [1]]);
  });

});

describe('C8: the TransactionEditor root is keyboard reachable', () => {
  it('C8: the editor root has tabindex 0 and a role', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    const editor = await openTxEditor();
    const root = editor.closest('.tx-editor') as HTMLElement;
    expect(root.getAttribute('tabindex')).toBe('0');
    expect(root.getAttribute('role')).not.toBeNull();
  });

  it('C8: Enter on the focused editor root does not close the editor', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    const editor = await openTxEditor();
    const root = editor.closest('.tx-editor') as HTMLElement;
    root.focus();
    expect(document.activeElement).toBe(root);
    await userEvent.keyboard('{Enter}');
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeNull();
  });
});

describe('O1: the Plan amount editor is a popover with a segmented scope', () => {
  it('O1: the editor renders in a role=dialog inside document.body, outside the grid', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    const g = await openPlanEditor();
    const dialog = screen.queryByRole('dialog');
    expect(dialog, 'a role=dialog popover').not.toBeNull();
    expect(g.contains(dialog)).toBe(false);
  });

  it('O1: the scope is a radiogroup with the radios "This month" and "From this month on"', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await openPlanEditor();
    const group = screen.queryByRole('radiogroup');
    expect(group, 'a radiogroup for the scope').not.toBeNull();
    const names = within(group as HTMLElement).getAllByRole('radio').map((r) => r.textContent?.trim());
    expect(names).toEqual(['This month', 'From this month on']);
  });

  it('O1: Save is btn (primary) and Cancel is btn-ghost', async () => {
    stub();
    mount(<PlanScreen />, '/plan?currency=UAH');
    await openPlanEditor();
    const save = screen.getByRole('button', { name: 'Save' });
    expect(classes(save)).toContain('btn');
    expect(classes(screen.getByRole('button', { name: 'Cancel' }))).toContain('btn-ghost');
  });
});

describe('O3: a long Plan subcategory name carries a title with the full name', () => {
  it('O3: the subcategory cell has title = the full name', async () => {
    const long = 'Groceries and household supplies for the whole family';
    const plan = {
      ...PLAN,
      categories: [{ ...PLAN.categories[0], subcategories: [{ subcategory: long, cells: PLAN.categories[0].subcategories[0].cells }] }],
    };
    stub({ plan });
    mount(<PlanScreen />, '/plan?currency=UAH');
    const g = await planGrid();
    await userEvent.click(within(g).getByRole('button', { name: /Food/ }));
    const td = within(g).getByText(long).closest('td') as HTMLElement;
    expect(td.getAttribute('title')).toBe(long);
  });
});

describe('V14: the inline editor closes on Escape', () => {
  it('V14: Escape inside the Transactions editor closes it', async () => {
    stub();
    mount(<TransactionsScreen />, '/transactions');
    const editor = await openTxEditor();
    within(editor).getByLabelText('Category').focus();
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Save' })).toBeNull());
  });
});

describe('V20: Plan with no rows shows the kit empty state', () => {
  it('V20: an empty plan renders a status region with a title', async () => {
    stub({ plan: { months: [], categories: [], total: [], open_month: null } });
    mount(<PlanScreen />, '/plan?currency=UAH');
    await waitFor(() => expect(screen.queryByText('Loading…')).toBeNull());
    const status = screen.queryByRole('status');
    expect(status, 'a role=status empty state').not.toBeNull();
    expect(status).toHaveTextContent(/\S{3,}/);
  });
});
