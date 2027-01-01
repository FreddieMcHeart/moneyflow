import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CategoryLine, CycleScreen, SubLine } from '../api';
import { ChevronDown, ChevronRight } from '../components/Icons';
import { money, planText } from '../format';
import cycleMock from '../mocks/cycle.json';
import metaMock from '../mocks/meta.json';
import { noBank } from '../test/bankLoad';
import { ThisCycleScreen } from './ThisCycle';

// MF-56: "Plan vs actual" folds its categories in the wide layout, as the phone layout does.

const BASE = cycleMock as unknown as CycleScreen;

const sub = (subcategory: string, over: Partial<SubLine> = {}): SubLine => ({
  subcategory,
  plan: '200.00',
  spent: '150.00',
  left: '50.00',
  state: 'ok',
  count: 3,
  closed: false,
  ...over,
});
const cat = (category: string, subcategories: SubLine[]): CategoryLine => ({
  category,
  plan: '900.00',
  spent: '300.00',
  left: '600.00',
  state: 'ok',
  count: 4,
  subcategories,
});

// Food has an open line (Close) and a closed one (Undo); Kids has one line; Rent has none.
const data: CycleScreen = {
  ...BASE,
  headline: { ...BASE.headline, month: '2099-01', open: true, days_left: 11 },
  categories: [
    cat('Food', [sub('Groceries'), sub('Coffee', { spent: '50.00', left: '0.00', closed: true })]),
    cat('Kids', [sub('Toys')]),
    cat('Rent', []),
  ],
  coming_up: [],
  due_left: '0.00',
  due_set: true,
  to_review: [],
};

const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } });

async function show(phone = false) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: phone && query.includes('max-width: 639px'),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }));
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === '/api/bank-load') return Promise.resolve(noBank());
    if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
    if (url.startsWith('/api/cycle')) return Promise.resolve(json(data));
    return Promise.reject(new Error('unexpected url ' + url));
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ThisCycleScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole('heading', { name: 'Plan vs actual' });
}

const panel = () => screen.getByRole('heading', { name: 'Plan vs actual' }).closest('section') as HTMLElement;
const group = (name: string) => within(panel()).getByText(new RegExp('^\\s*' + name + '$')).closest('li.cat-group') as HTMLElement;
const toggle = (name: string) => within(panel()).queryByRole('button', { name });
const line = (name: string) => within(panel()).queryByText(name, { selector: '.line-name' });
const shownLines = () => ['Groceries', 'Coffee', 'Toys'].filter((n) => line(n) !== null);
const button = (name: string): HTMLElement => {
  const b = toggle(name);
  expect(b, 'button named ' + name).not.toBeNull();
  return b as HTMLElement;
};
const arrowOf = (b: HTMLElement) => b.querySelector('svg')?.innerHTML;
const markupOf = (icon: React.ReactElement) => {
  const r = render(icon);
  const html = r.container.querySelector('svg')?.innerHTML;
  r.unmount();
  return html;
};

beforeEach(() => localStorage.clear());
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('Plan vs actual, wide layout: folding', () => {
  it('starts with every category folded, no subcategory line in the DOM', async () => {
    await show();
    expect(shownLines()).toEqual([]);
    expect(panel().querySelectorAll('li.sub')).toHaveLength(0);
  });

  it('a category with subcategories has a button named after it', async () => {
    await show();
    expect(toggle('Food')).not.toBeNull();
    expect(toggle('Food')).toHaveClass('row-open');
    expect(toggle('Kids')).not.toBeNull();
  });

  it('a folded category button says aria-expanded false', async () => {
    await show();
    expect(button('Food')).toHaveAttribute('aria-expanded', 'false');
  });

  it('the category button is a real button of type "button"', async () => {
    await show();
    const b = button('Food');
    expect(b.tagName).toBe('BUTTON');
    expect(b).toHaveAttribute('type', 'button');
  });

  it('a click opens the lines and says aria-expanded true', async () => {
    await show();
    await userEvent.click(button('Food'));
    expect(button('Food')).toHaveAttribute('aria-expanded', 'true');
    expect(shownLines()).toEqual(['Groceries', 'Coffee']);
  });

  it('a second click folds the lines again', async () => {
    await show();
    await userEvent.click(button('Food'));
    await userEvent.click(button('Food'));
    expect(button('Food')).toHaveAttribute('aria-expanded', 'false');
    expect(shownLines()).toEqual([]);
  });

  it.each([
    ['Enter', '{Enter}'],
    ['Space', ' '],
  ])('%s opens the lines and folds them again', async (_name, key) => {
    await show();
    const user = userEvent.setup();
    button('Food').focus();
    await user.keyboard(key);
    expect(shownLines()).toEqual(['Groceries', 'Coffee']);
    await user.keyboard(key);
    expect(shownLines()).toEqual([]);
  });

  it('a folded category button shows the ChevronRight arrow', async () => {
    await show();
    expect(arrowOf(button('Food'))).toBe(markupOf(<ChevronRight />));
  });

  it('an open category button shows the ChevronDown arrow', async () => {
    await show();
    await userEvent.click(button('Food'));
    expect(arrowOf(button('Food'))).toBe(markupOf(<ChevronDown />));
  });

  it('a category with no subcategories has no button and no arrow, only its name', async () => {
    await show();
    expect(toggle('Rent')).toBeNull();
    const name = group('Rent').querySelector('.cname') as HTMLElement;
    expect(name.querySelector('button, svg')).toBeNull();
    expect(name.textContent).toBe('Rent 4 tx');
  });

  it('a folded category still shows its name, count, amounts, chip and bar', async () => {
    await show();
    const row = group('Food').querySelector('.row.cat') as HTMLElement;
    expect(row.querySelector('.cname')?.textContent).toContain('Food');
    expect(row.querySelector('.cname')?.textContent).toContain('4 tx');
    expect(row.querySelector('.cat-amounts')?.textContent).toBe(money('300.00', 'ALL') + ' / ' + planText('900.00', 'ALL'));
    expect(row.querySelector('.chip-cat')?.textContent).toBe(money('600.00', 'ALL') + ' left');
    expect(row.querySelector('.bar > i')).not.toBeNull();
  });

  it('opening one category leaves the others folded', async () => {
    await show();
    await userEvent.click(button('Food'));
    expect(button('Kids')).toHaveAttribute('aria-expanded', 'false');
    expect(shownLines()).toEqual(['Groceries', 'Coffee']);
  });

  it('two open categories stay open together', async () => {
    await show();
    await userEvent.click(button('Food'));
    await userEvent.click(button('Kids'));
    expect(button('Food')).toHaveAttribute('aria-expanded', 'true');
    expect(button('Kids')).toHaveAttribute('aria-expanded', 'true');
    expect(shownLines()).toEqual(['Groceries', 'Coffee', 'Toys']);
  });

  it('a folded category has no Close and no Undo', async () => {
    await show();
    expect(within(panel()).queryByRole('button', { name: 'Close Groceries' })).toBeNull();
    expect(within(panel()).queryByRole('button', { name: 'Undo Coffee' })).toBeNull();
  });

  it('Close and Undo are there while their category is open, and leave when it folds', async () => {
    await show();
    await userEvent.click(button('Food'));
    expect(within(panel()).queryByRole('button', { name: 'Close Groceries' })).not.toBeNull();
    expect(within(panel()).queryByRole('button', { name: 'Undo Coffee' })).not.toBeNull();
    await userEvent.click(button('Food'));
    expect(within(panel()).queryByRole('button', { name: 'Close Groceries' })).toBeNull();
    expect(within(panel()).queryByRole('button', { name: 'Undo Coffee' })).toBeNull();
  });
});

describe('Plan vs actual, phone layout', () => {
  it('still starts folded and opens and folds a category with its button', async () => {
    await show(true);
    expect(shownLines()).toEqual([]);
    await userEvent.click(button('Food'));
    expect(button('Food')).toHaveAttribute('aria-expanded', 'true');
    expect(shownLines()).toEqual(['Groceries', 'Coffee']);
    await userEvent.click(button('Food'));
    expect(shownLines()).toEqual([]);
  });
});
