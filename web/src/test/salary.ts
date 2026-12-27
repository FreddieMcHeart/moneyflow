// Made-up salaries and a fetch stub for the MF-52 screens.
import { screen, within } from '@testing-library/react';
import { vi } from 'vitest';
import type { Meta, RulingChange, Salary, SalaryEffect, TransactionsScreen, WaitingSalary } from '../api';
import cycleMock from '../mocks/cycle.json';
import metaMock from '../mocks/meta.json';
import { noBank } from './bankLoad';

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

export const waiting = (id = 's1', over: Partial<WaitingSalary> = {}): WaitingSalary => ({
  transaction_id: id, date: '2099-01-29', amount: '1000.00', currency: 'USD', amount_uah: null,
  description: 'Sample salary', ...over,
});

export const salaryOf = (over: Partial<Salary> = {}): Salary => ({
  ...waiting(), month: null, start: null, months: ['2098-12', '2099-01', '2099-02'], suggested_month: '2099-02', ...over,
});

export const ANSWERED = salaryOf({ month: '2099-02', start: '2099-01-29' });

export const effectOf = (month: string, start: string, over: Partial<SalaryEffect> = {}): SalaryEffect => ({
  month, start, month_start: start, start_changes: true,
  previous: { month: '2099-01', end: '2099-01-28' }, moved: 6, counted_month: month, ...over,
});

export const REMOVAL: SalaryEffect = {
  month: '2099-02', start: null, month_start: null, start_changes: true,
  previous: { month: '2099-01', end: null }, moved: 6, counted_month: null,
};

export type Call = { url: string; method: string; body: unknown };

export type Stub = {
  meta?: Partial<Meta>;
  salary?: Salary;
  cycle?: () => Response;
  transactions?: TransactionsScreen;
  history?: RulingChange[];
  // return undefined for the default answer
  preview?: (query: URLSearchParams, id: string) => Response | Promise<Response> | undefined;
  put?: (n: number) => Response | undefined;
  del?: () => Response;
  bank?: () => Response;
};

/** The default preview: the asked start, else the salary's day for February and the 1st for another month. */
function defaultPreview(query: URLSearchParams): Response {
  if (query.get('remove') === 'true') return json(REMOVAL);
  const month = query.get('month') as string;
  const start = query.get('start') ?? (month === '2099-02' ? '2099-01-29' : month + '-01');
  return json(effectOf(month, start));
}

export function stubSalaryApi(opts: Stub = {}) {
  const calls: Call[] = [];
  let list: WaitingSalary[] = opts.meta?.waiting_salaries ?? [];
  let puts = 0;
  const answer = async (url: string, method: string, body: unknown): Promise<Response> => {
    const { pathname, searchParams } = new URL(url, 'http://app.test');
    const salary = /^\/api\/salaries\/([^/]+)(\/preview|\/month)?$/.exec(pathname);
    if (salary) {
      const [, id, tail] = salary;
      if (tail === '/preview') return (await opts.preview?.(searchParams, id)) ?? defaultPreview(searchParams);
      if (tail === '/month' && method === 'PUT') {
        const custom = opts.put?.(puts++);
        if (custom) return custom;
        list = list.filter((w) => w.transaction_id !== id);
        const b = body as { month: string; start: string };
        return json(effectOf(b.month, b.start));
      }
      if (tail === '/month' && method === 'DELETE') return opts.del?.() ?? json(REMOVAL);
      return json({ ...(opts.salary ?? salaryOf()), transaction_id: id });
    }
    if (pathname === '/api/meta') return json({ ...metaMock, ...opts.meta, waiting_salaries: list });
    if (pathname === '/api/bank-load') return opts.bank?.() ?? noBank();
    if (pathname === '/api/cycle') return opts.cycle?.() ?? json(cycleMock);
    if (pathname === '/api/categories') return json({ categories: [{ category: 'Income', subcategories: ['Salary', 'Bonus'] }] });
    if (pathname.endsWith('/history')) return json(opts.history ?? []);
    if (pathname.endsWith('/category')) return json({});
    if (pathname === '/api/transactions') return json(opts.transactions);
    return json({ detail: 'not stubbed' }, 500);
  };
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined;
    calls.push({ url, method, body });
    return answer(url, method, body);
  }));
  const writes = () => calls.filter((c) => c.method !== 'GET');
  const previews = () => calls.filter((c) => c.url.includes('/preview')).map((c) => new URL(c.url, 'http://app.test').searchParams);
  return { calls, writes, previews };
}

export function stubMedia(phone = false): void {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: phone && query.includes('max-width'),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }));
}

export const flat = (el: Element): string => (el.textContent ?? '').replace(/\s+/g, ' ');

/** A start of the "Counts from" control: a radio or a toggle button, by its whole name. */
export function startOption(root: HTMLElement, name: string): HTMLElement {
  const q = within(root);
  const found = [...q.queryAllByRole('radio', { name }), ...q.queryAllByRole('button', { name })];
  if (found.length !== 1) throw new Error(`${found.length} start options named "${name}"`);
  return found[0];
}

export const isOn = (el: HTMLElement): boolean =>
  el.getAttribute('aria-pressed') === 'true' || el.getAttribute('aria-checked') === 'true' || (el as HTMLInputElement).checked === true;

/** The dialog opened last. */
export const topDialog = (): HTMLElement => screen.getAllByRole('dialog').at(-1) as HTMLElement;
