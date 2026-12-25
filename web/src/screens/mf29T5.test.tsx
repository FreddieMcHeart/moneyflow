import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta, MonthsScreen as MonthsData, TransactionsScreen as TxData, TxRow } from '../api';
import metaMock from '../mocks/meta.json';
import monthsMock from '../mocks/months.json';
import txMock from '../mocks/transactions.json';
import { MonthsScreen } from './Months';
import { TransactionsScreen } from './Transactions';

// MF-29/T5 (red): DOM side of t5-design.md decisions 1 and 6. Mock data only.
const MONTHS = monthsMock as unknown as MonthsData;
const TX = txMock as unknown as TxData;
const META = metaMock as unknown as Meta;
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });

const row = (id: string, mcc: string | null): TxRow => ({
  transaction_id: id,
  part: 0,
  date: '2099-01-02',
  description: 'Row ' + id,
  account: 'Main card',
  category: null,
  subcategory: null,
  amount: '-120.50',
  currency: 'UAH',
  amount_uah: null,
  mcc,
  editable: true,
  ruled: false, salary: false,
});

function stub(handler: (url: string) => Response) {
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(handler(String(input)))));
}
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, media: '', onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }));
});
afterEach(() => vi.unstubAllGlobals());

async function averages(): Promise<HTMLElement> {
  stub(() => json(MONTHS));
  render(
    <QueryClientProvider client={client()}>
      <MemoryRouter initialEntries={['/months']}>
        <MonthsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const region = await screen.findByRole('region', { name: 'Averages' });
  expect(region.tagName).toBe('SECTION');
  return region;
}

describe('MF-29/T5 D1: Months totals reuse the This cycle StatCard (decision 1)', () => {
  it('Averages holds four section.stat-card cards', async () => {
    const avg = await averages();
    expect(avg.querySelectorAll('section.stat-card').length).toBe(4);
  });

  it('the cards are Income, Plan, Spent, Balance, in that order, each label in .scard-lab', async () => {
    const avg = await averages();
    const labels = Array.from(avg.querySelectorAll('.stat-card .scard-lab')).map((e) => e.textContent);
    expect(labels).toEqual(['Income', 'Plan', 'Spent', 'Balance']);
  });

  it('each card has an icon svg in .scard-top', async () => {
    const avg = await averages();
    const cards = Array.from(avg.querySelectorAll('.stat-card'));
    expect(cards.length).toBe(4);
    expect(cards.map((c) => c.querySelectorAll('.scard-top svg').length)).toEqual([1, 1, 1, 1]);
  });

  it('class map: Income stat-income, Plan stat-plan, Spent stat-spent, Balance carries the left-card class stat-left', async () => {
    const avg = await averages();
    const cls = Array.from(avg.querySelectorAll('.stat-card')).map((c) => ['stat-income', 'stat-plan', 'stat-spent', 'stat-left'].filter((k) => c.classList.contains(k)));
    expect(cls).toEqual([['stat-income'], ['stat-plan'], ['stat-spent'], ['stat-left']]);
  });

  it('each card has the figure in .scard-big and the caption "N cycles" in .scard-cap', async () => {
    const avg = await averages();
    const n = MONTHS.averages.cycles_counted;
    const cards = Array.from(avg.querySelectorAll('.stat-card'));
    expect(cards.length).toBe(4);
    for (const c of cards) {
      expect(c.querySelector('.scard-big')?.textContent ?? '').not.toBe('');
      expect(c.querySelector('.scard-cap')).toHaveTextContent(n + ' cycles');
    }
  });

  it('the old markup is gone: no p.eyebrow, no p.stat-note, no div.stat in Averages', async () => {
    const avg = await averages();
    expect({ eyebrow: avg.querySelectorAll('p.eyebrow').length, note: avg.querySelectorAll('p.stat-note').length, stat: avg.querySelectorAll('div.stat').length }).toEqual({ eyebrow: 0, note: 0, stat: 0 });
  });

  it('the wrapper keeps stat-grid months-stats and the --chars hint', async () => {
    const avg = await averages();
    expect(avg).toHaveClass('stat-grid', 'months-stats');
    expect(avg.style.getPropertyValue('--chars')).not.toBe('');
  });
});

async function review(): Promise<HTMLElement> {
  const data = { ...TX, month: '2099-01', groups: [], to_review: [row('a', '5411'), row('b', null)] } as TxData;
  stub((url) => (url.startsWith('/api/meta') ? json(META) : json(data)));
  render(
    <QueryClientProvider client={client()}>
      <MemoryRouter initialEntries={['/transactions?month=2099-01']}>
        <TransactionsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.findByRole('region', { name: 'To review' });
}

describe('MF-29/T5 V13: Transactions To review MCC chip (decision 6)', () => {
  it('a row with an MCC renders the value inside span.chip-mcc in the .col-mcc cell', async () => {
    const panel = await review();
    const cell = within(panel).getByText('Row a').closest('tr')?.querySelector('td.col-mcc');
    const chip = cell?.querySelector('span.chip-mcc');
    expect(chip, 'span.chip-mcc in the MCC cell').not.toBeNull();
    expect(chip?.textContent).toContain('5411');
  });

  it('a row with no MCC renders a plain "—" with no chip', async () => {
    const panel = await review();
    const cell = within(panel).getByText('Row b').closest('tr')?.querySelector('td.col-mcc');
    expect(cell?.textContent?.trim()).toBe('—');
    expect(cell?.querySelector('.chip-mcc')).toBeNull();
  });
});
