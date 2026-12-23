import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import type { CycleScreen, SubLine } from '../api';
import { Toast } from '../components/Toast';
import cycleMock from '../mocks/cycle.json';
import metaMock from '../mocks/meta.json';
import { ThisCycleScreen } from './ThisCycle';

// MF-42/T5, fix round 1: focus, the write lock, and the layout rules.

const BASE = cycleMock as unknown as CycleScreen;
const sub = (subcategory: string): SubLine => ({ subcategory, plan: '200.00', spent: '150.00', left: '50.00', state: 'ok', count: 2, closed: false });
const due = (category: string) => ({ category, subcategory: null, plan: '500.00', spent: '100.00', left: '400.00', due: '2099-01-12', days: 2 });
const data: CycleScreen = {
  ...BASE,
  headline: { ...BASE.headline, month: '2099-01', open: true },
  categories: [{ category: 'Food', plan: '400.00', spent: '300.00', left: '100.00', state: 'ok', count: 4, subcategories: [sub('Groceries'), sub('Coffee')] }],
  coming_up: [due('Rent'), due('Gym')],
  due_left: '800.00',
  due_set: true,
  to_review: [],
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

// holdReload: every cycle load after the first never answers. holdPut: no write answers.
function show(opts: { holdReload?: boolean; holdPut?: boolean; fail?: boolean } = {}) {
  const state = structuredClone(data);
  const writes: unknown[] = [];
  let reads = 0;
  const never = new Promise<Response>(() => undefined);
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
    if (url.startsWith('/api/cycle')) return ++reads > 1 && opts.holdReload ? never : Promise.resolve(json(state));
    const body = JSON.parse(String(init?.body)) as { category: string };
    writes.push(body);
    if (opts.holdPut) return never;
    if (opts.fail) return Promise.resolve(json({ detail: 'no open month' }, 409));
    state.coming_up = state.coming_up.filter((i) => i.category !== body.category);
    return Promise.resolve(json({ updated: 1 }));
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ThisCycleScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { writes };
}

const tick = (name: string) => screen.findByRole('button', { name: 'Close ' + name });
const comingPanel = () => screen.getByRole('heading', { name: 'Coming up' }).closest('section') as HTMLElement;

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem('mf-write-token', 'tok-1');
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('focus after Close in Coming up', () => {
  it('moves to the panel once the row is gone', async () => {
    show();
    await userEvent.click(await tick('Rent'));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Close Rent' })).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(comingPanel()));
  });

  it('stays on the tick when the write fails', async () => {
    show({ fail: true });
    const button = await tick('Rent');
    await userEvent.click(button);
    await screen.findByText('Close failed, try again');
    expect(document.activeElement).toBe(button);
  });

  it('is left alone when it is not on the leaving row', async () => {
    show();
    await userEvent.click(await tick('Rent'));
    const other = await tick('Gym');
    other.focus();
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Close Rent' })).toBeNull());
    expect(document.activeElement).toBe(other);
  });
});

describe('the write token field', () => {
  it.each(['Rent', 'Groceries'])('takes the focus when Close %s opens it, and gives it back', async (name) => {
    localStorage.clear();
    show();
    const button = await tick(name);
    await userEvent.click(button);
    const field = await screen.findByLabelText('Write token');
    expect(document.activeElement).toBe(field);
    await userEvent.type(field, 'tok-new{Enter}');
    expect(document.activeElement).toBe(button);
  });
});

describe('the write lock', () => {
  it('lets another line be closed while the reload is still running', async () => {
    const { writes } = show({ holdReload: true });
    await userEvent.click(await tick('Rent'));
    await userEvent.click(await tick('Gym'));
    await waitFor(() => expect(writes).toHaveLength(2));
  });

  it('sends one request for a double click during the write', async () => {
    const { writes } = show({ holdPut: true });
    await userEvent.dblClick(await tick('Rent'));
    expect(writes).toHaveLength(1);
  });
});

const css = (readFileSync('src/styles/app.css', 'utf8') as string).replace(/\/\*[\s\S]*?\*\//g, '');
const bodyOf = (selector: string) =>
  [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => m[1]?.trim() === selector)
    .map((m) => m[2])
    .join(';');

describe('layout', () => {
  it('puts the phone toast above the measured tab bar', () => {
    expect(bodyOf('.toast')).toContain('bottom: calc(var(--tabbar-h, 88px) + var(--s2))');
    const bar = document.body.appendChild(document.createElement('nav'));
    bar.className = 'tabbar';
    Object.defineProperty(bar, 'offsetHeight', { value: 91 });
    render(<Toast message="m" actionLabel="Undo" onAction={() => undefined} onDismiss={() => undefined} />);
    expect(screen.getByRole('status').style.getPropertyValue('--tabbar-h')).toBe('91px');
    bar.remove();
  });

  it('draws the phone line button 28 px high with a 44 px hit area', () => {
    expect(bodyOf('.phone-sub .line-btn')).toContain('height: 28px');
    expect(bodyOf('.phone-sub .line-btn')).toContain('margin: calc(var(--s2) - var(--s1)) 0 0');
    expect(bodyOf('.phone-sub .line-btn::after')).toContain('inset: calc(-1 * var(--s2) - 1px) 0');
  });

  it('breaks a long phone name instead of letting it leave the row', () => {
    expect(bodyOf('.phone-sub .line-name')).toContain('min-width: 0');
    expect(bodyOf('.phone-sub .line-name')).toContain('overflow-wrap: anywhere');
  });

  it('keeps the dot beside a wrapping name, with the count and the button after the name', async () => {
    show();
    const button = await tick('Coffee');
    const cname = button.closest('.cname') as HTMLElement;
    expect([...cname.children].map((c) => c.className)).toEqual(['cat-dot', 'line-text']);
    const text = cname.children[1] as HTMLElement;
    expect(within(text).getByText('Coffee')).toBeInTheDocument();
    expect(text).toHaveTextContent('Coffee 2 tx');
    expect(text).toContainElement(button);
    expect(bodyOf('.cat.sub .cname')).not.toContain('flex-wrap');
  });
});
