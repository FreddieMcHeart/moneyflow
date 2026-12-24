import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { listOptions, pickOption } from '../test/select';
import type { IncomeCell, PlanScreen as PlanData } from '../api';
import { PlanScreen } from './Plan';

// --- MF-51/T3: the payout date of an income source ---
// M1 is before the open month M2, so the months cross a year.
const M1 = '2098-12';
const M2 = '2099-01';
const M3 = '2099-02';
const M4 = '2099-03';
const MONTHS = [M1, M2, M3, M4];

const paid = (month: string, day: number | null, prev: boolean, date: string | null): IncomeCell => ({
  month,
  amount: '100.00',
  currency: 'UAH',
  native: '100.00',
  due_day: day,
  due_prev_month: prev,
  payout_date: date,
});
const noLine = (month: string): IncomeCell => ({ ...paid(month, null, false, null), amount: '0.00', native: null });
const plain = (month: string) => ({ month, amount: '200.00', currency: 'UAH', native: '200.00' });

const DATA: PlanData = {
  months: MONTHS,
  open_month: M2,
  income: [
    {
      subcategory: 'Main job',
      cells: [paid(M1, 30, true, '2098-11-30'), paid(M2, 30, true, '2098-12-30'), paid(M3, 31, true, '2099-01-31'), paid(M4, 31, true, '2099-02-28')],
    },
    { subcategory: 'Side job', cells: [paid(M1, null, false, null), paid(M2, 15, false, '2099-01-15'), paid(M3, null, false, null), noLine(M4)] },
  ],
  income_total: MONTHS.map(plain),
  left: [],
  categories: [
    {
      category: 'Subscriptions',
      cells: MONTHS.map(plain),
      subcategories: [{ subcategory: 'Music', cells: MONTHS.map((m) => ({ ...plain(m), due_day: 5 })) }],
    },
  ],
  total: MONTHS.map(plain),
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

type Put = { url: string; body: unknown };

function renderPlan(opts: { put?: () => Response | Promise<Response> } = {}) {
  const puts: Put[] = [];
  let planReads = 0;
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'PUT') {
      puts.push({ url, body: JSON.parse(String(init.body)) as unknown });
      return Promise.resolve((opts.put ?? (() => json({ updated: 1 })))());
    }
    if (!url.startsWith('/api/plan')) return Promise.resolve(json({}, 404));
    planReads += 1;
    return Promise.resolve(json(DATA));
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/plan?currency=UAH']}>
        <PlanScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { puts, planReads: () => planReads };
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
  localStorage.clear();
  vi.unstubAllGlobals();
});

const grid = () => screen.findByRole('region', { name: 'Plan ahead' });
const cellOf = (g: HTMLElement, row: string, month: string) =>
  within(within(g).getByText(row).closest('tr') as HTMLElement).getAllByRole('cell')[MONTHS.indexOf(month) + 1] as HTMLElement;
const payName = (source: string, month: string, shown: string) => `Payout date for ${source}, ${month}: ${shown}`;
const dialogName = (source: string, month: string) => `Payout date, ${source}, ${month}`;

async function openPay(source: string, month: string, shown: string) {
  const g = await grid();
  await userEvent.click(within(g).getByRole('button', { name: payName(source, month, shown) }));
  return screen.findByRole('dialog', { name: dialogName(source, month) });
}
const openMain = () => openPay('Main job', M2, '30 Dec');
const openSide = () => openPay('Side job', M2, '15 Jan');
const openEmpty = () => openPay('Side job', M3, 'not set');

const dayBox = (d: HTMLElement) => within(d).getByRole('combobox', { name: 'Day' });
const monthBox = (d: HTMLElement) => within(d).getByRole('combobox', { name: 'Month' });
const press = (d: HTMLElement, name: string) => userEvent.click(within(d).getByRole('button', { name }));
const chosen = (d: HTMLElement, name: string) => {
  const el = within(d).getByText(name).closest('button') as HTMLElement;
  return el.getAttribute('aria-pressed') ?? el.getAttribute('aria-checked');
};
const dialogNames = () => screen.getAllByRole('dialog').map((d) => d.getAttribute('aria-label'));
const pressEnter = async (el: HTMLElement) => {
  el.focus();
  await userEvent.keyboard('{Enter}');
};

describe('MF-51 payout date under an income amount', () => {
  it.each([
    ['Main job', M2, '30 Dec'],
    ['Main job', M3, '31 Jan'],
    ['Main job', M4, '28 Feb'],
    ['Side job', M2, '15 Jan'],
  ])('%s, %s has a button "%s" under its amount', async (source, month, shown) => {
    renderPlan();
    const cell = cellOf(await grid(), source, month);
    const button = within(cell).getByRole('button', { name: payName(source, month, shown) });
    expect(button.textContent?.trim()).toBe(shown);
    const amount = within(cell).getByRole('button', { name: `Edit ${source}, ${month}` });
    expect(amount.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('a line without a date has a "set date" button named "not set"', async () => {
    renderPlan();
    const cell = cellOf(await grid(), 'Side job', M3);
    const button = within(cell).getByRole('button', { name: payName('Side job', M3, 'not set') });
    expect(button.textContent?.trim()).toBe('set date');
  });

  it('a past month shows its date as text, with no button', async () => {
    renderPlan();
    const cell = cellOf(await grid(), 'Main job', M1);
    expect(cell).toHaveTextContent('30 Nov');
    expect(within(cell).queryByRole('button', { name: /^Payout date/ })).toBeNull();
  });

  it('a past month without a date shows nothing', async () => {
    renderPlan();
    const cell = cellOf(await grid(), 'Side job', M1);
    expect(cell).not.toHaveTextContent('set date');
    expect(within(cell).queryByRole('button', { name: /^Payout date/ })).toBeNull();
  });

  it('a cell without a plan line has no date control', async () => {
    renderPlan();
    const cell = cellOf(await grid(), 'Side job', M4);
    expect(cell).not.toHaveTextContent('set date');
    expect(within(cell).queryByRole('button', { name: /^Payout date/ })).toBeNull();
  });

  it('total rows and spending rows have no date control', async () => {
    renderPlan();
    const g = await grid();
    await userEvent.click(within(g).getByRole('button', { name: /Subscriptions/ }));
    const rows = ['Expected income', 'Total planned', 'Music'].map((text) => within(g).getAllByText(text).at(-1)?.closest('tr') as HTMLElement);
    rows.push(within(g).getByRole('button', { name: /Subscriptions/ }).closest('tr') as HTMLElement);
    for (const row of rows) {
      expect(row).not.toHaveTextContent('set date');
      expect(within(row).queryByRole('button', { name: /^Payout date/ })).toBeNull();
    }
  });
});

describe('MF-51 payout date popover', () => {
  it('is named after the source and month, with the title and both under it', async () => {
    renderPlan();
    const d = await openMain();
    expect(within(d).getByText('Payout date')).toBeInTheDocument();
    expect(within(d).getByText(`Main job · ${M2}`)).toBeInTheDocument();
  });

  it('opens with the day and "The month before" of the cell', async () => {
    renderPlan();
    const d = await openMain();
    expect(dayBox(d)).toHaveTextContent(/^30$/);
    expect(monthBox(d)).toHaveTextContent(/^The month before \(Dec\)$/);
  });

  it('opens with the day and "This month" of the cell', async () => {
    renderPlan();
    const d = await openSide();
    expect(dayBox(d)).toHaveTextContent(/^15$/);
    expect(monthBox(d)).toHaveTextContent(/^This month \(Jan\)$/);
  });

  it('opens without a date as "No day" and "This month"', async () => {
    renderPlan();
    const d = await openEmpty();
    expect(dayBox(d)).toHaveTextContent(/^No day$/);
    expect(monthBox(d)).toHaveTextContent(/^This month \(Feb\)$/);
  });

  it('names both months across a year', async () => {
    renderPlan();
    const d = await openMain();
    expect(await listOptions(userEvent.setup(), monthBox(d))).toEqual(['This month (Jan)', 'The month before (Dec)']);
  });

  it('lists "No day" and 1 to 31 under Day', async () => {
    renderPlan();
    const d = await openMain();
    expect(await listOptions(userEvent.setup(), dayBox(d))).toEqual(['No day', ...Array.from({ length: 31 }, (_, i) => String(i + 1))]);
  });

  it('opens with "Only this month" chosen', async () => {
    renderPlan();
    const d = await openMain();
    expect(chosen(d, 'Only this month')).toBe('true');
    expect(chosen(d, 'Every month from this one')).toBe('false');
  });

  it('says the date is for information only', async () => {
    renderPlan();
    const d = await openMain();
    expect(within(d).getByText('For information only: it opens no cycle and is not shown in Coming up.')).toBeInTheDocument();
  });
});

describe('MF-51 payout date saving', () => {
  const body = (subcategory: string, due_day: number | null, previous_month: boolean, forward = false, month = M2) => ({
    month,
    category: 'Income',
    subcategory,
    due_day,
    forward,
    previous_month,
  });
  const sentOnce = async (puts: Put[], expected: unknown) => {
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toStrictEqual({ url: '/api/plan/due-day', body: expected });
  };

  it('Save sends one PUT for one month, month before kept', async () => {
    const { puts } = renderPlan();
    await press(await openMain(), 'Save');
    await sentOnce(puts, body('Main job', 30, true));
  });

  it('"Every month from this one" is sent as forward true', async () => {
    const { puts } = renderPlan();
    const d = await openMain();
    await userEvent.click(within(d).getByText('Every month from this one'));
    await press(d, 'Save');
    await sentOnce(puts, body('Main job', 30, true, true));
  });

  it('this month is sent as previous_month false', async () => {
    const { puts } = renderPlan();
    await press(await openSide(), 'Save');
    await sentOnce(puts, body('Side job', 15, false));
  });

  it('a picked day and "The month before" are sent', async () => {
    const { puts } = renderPlan();
    const d = await openEmpty();
    await pickOption(userEvent.setup(), dayBox(d), '12');
    await pickOption(userEvent.setup(), monthBox(d), 'The month before (Jan)');
    await press(d, 'Save');
    await sentOnce(puts, body('Side job', 12, true, false, M3));
  });

  it('"Remove the date" sets "No day" and writes nothing before Save', async () => {
    const { puts } = renderPlan();
    const d = await openMain();
    await press(d, 'Remove the date');
    expect(dayBox(d)).toHaveTextContent(/^No day$/);
    expect(puts).toHaveLength(0);
  });

  it('Save after "Remove the date" sends null and false', async () => {
    const { puts } = renderPlan();
    const d = await openMain();
    await press(d, 'Remove the date');
    await press(d, 'Save');
    await sentOnce(puts, body('Main job', null, false));
  });

  it('Cancel closes the popover and writes nothing', async () => {
    const { puts } = renderPlan();
    const d = await openMain();
    await press(d, 'Cancel');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(puts).toHaveLength(0);
  });

  it('a successful save closes the popover, returns focus and reads the plan again', async () => {
    const { planReads } = renderPlan();
    const d = await openMain();
    const reads = planReads();
    await press(d, 'Save');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByRole('button', { name: payName('Main job', M2, '30 Dec') })).toHaveFocus();
    await waitFor(() => expect(planReads()).toBeGreaterThan(reads));
  });

  it('a failed save keeps the popover open with the message', async () => {
    renderPlan({ put: () => json({ detail: 'no plan line for this subcategory' }, 400) });
    const d = await openMain();
    await press(d, 'Save');
    expect(await within(d).findByRole('alert')).toHaveTextContent('no plan line for this subcategory');
    expect(screen.getByRole('dialog', { name: dialogName('Main job', M2) })).toBeInTheDocument();
  });

  it('Escape closes the popover and returns focus', async () => {
    renderPlan();
    await openMain();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: payName('Main job', M2, '30 Dec') })).toHaveFocus();
  });

  it('only one payout popover is open at a time', async () => {
    renderPlan();
    await openMain();
    await pressEnter(screen.getByRole('button', { name: payName('Side job', M2, '15 Jan') }));
    expect(dialogNames()).toEqual([dialogName('Side job', M2)]);
  });

  it('opening an amount editor closes the payout popover', async () => {
    renderPlan();
    await openMain();
    await pressEnter(screen.getByRole('button', { name: `Edit Side job, ${M2}` }));
    expect(dialogNames()).toEqual([`Plan amount for Side job, ${M2}`]);
  });

  it('opening the payout popover closes a due day popover', async () => {
    renderPlan();
    const g = await grid();
    await userEvent.click(within(g).getByRole('button', { name: /Subscriptions/ }));
    await userEvent.click(within(g).getByRole('button', { name: 'Due day for Music: day 5' }));
    await pressEnter(within(g).getByRole('button', { name: payName('Main job', M2, '30 Dec') }));
    expect(dialogNames()).toEqual([dialogName('Main job', M2)]);
  });
});
