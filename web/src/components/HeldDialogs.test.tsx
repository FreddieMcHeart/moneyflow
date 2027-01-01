import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { BankLoad as Load } from '../api';
import { balance } from '../format';
import metaMock from '../mocks/meta.json';
import { at, doneLoad, failedLoad, goingLoad } from '../test/bankLoad';
import { json, stubMedia } from '../test/salary';
import { BankLoad } from './BankLoad';

// MF-54/T8 (red). The two buttons of a transfer with no second side: the plan's "The page", Review focus 3 and 4.

type Answer = () => Response | Promise<Response>;
type Row = Load['held'][number];

const ROW: Row = {
  id: 't/1 ?#', description: 'Transfer to a card', day: '2030-01-09', amount: '250.00', currency: 'UAH',
  account: 'Blue card', reason: 'no_second_side', comment: '',
};
const SECOND: Row = { ...ROW, id: 't-2', description: 'Another transfer', day: '2030-01-08', amount: '90.00' };
const PATH = '/api/bank-load/held/t%2F1%20%3F%23';
const HELD = doneLoad(at(10, 7, 3), { held: [ROW] });
const SAVED = doneLoad(at(10, 7, 3));
const CATEGORIES = { categories: [{ category: 'Food', subcategories: ['Groceries', 'Cafe'] }, { category: 'Fun', subcategories: [] }] };
const LINE = `${ROW.description} · −250.00 ₴ · 2030-01-09`;
const SUM = balance('250.00', 'UAH');

let categories: unknown;
let get: Answer;
let post: Answer;
let calls: { url: string; method: string; body: unknown }[];

const answers = (body: unknown, status = 200): Answer => () => json(body, status);
const never: Answer = () => new Promise<Response>(() => undefined);
const gets = () => calls.filter((c) => c.method === 'GET' && c.url === '/api/bank-load').length;
const posts = () => calls.filter((c) => c.method === 'POST');

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2030, 0, 10, 12, 0, 0));
  calls = [];
  categories = CATEGORIES;
  get = answers(HELD);
  post = () => Promise.reject(new Error('no POST expected'));
  stubMedia();
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (method === 'POST') return Promise.resolve(post());
    if (url === '/api/bank-load') return Promise.resolve(get());
    if (url === '/api/categories') return Promise.resolve(json(categories));
    if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
    return Promise.reject(new Error('unexpected url ' + url));
  }));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const settle = async () => {
  for (let i = 0; i < 5; i++) await pass(1);
};

const probe = vi.fn(() => Promise.resolve(1));
function Probe() {
  useQuery({ queryKey: ['probe'], queryFn: probe, staleTime: Infinity });
  return null;
}

async function show(load: Load = HELD) {
  get = answers(load);
  probe.mockClear();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(['other'], 1); // on no screen: it must be marked stale too
  render(<QueryClientProvider client={client}><Probe /><BankLoad /></QueryClientProvider>);
  await settle();
  return client;
}

// all the text of an element, every kind of space as one plain space
const plain = (text: string) => text.replace(/\s+/g, ' ');
const page = () => plain(document.body.textContent ?? '');
const dialog = () => screen.queryByRole('dialog');
const inDialog = () => within(screen.getByRole('dialog'));
const words = () => plain(dialog()?.textContent ?? '');
const save = () => inDialog().getByRole('button', { name: 'Save' });
const reason = () => inDialog().getByRole('textbox', { name: 'Reason' });
const type = (value: string) => fireEvent.change(reason(), { target: { value } });
const cardButtons = (name: 'spending' | 'count') =>
  screen.queryAllByRole('button', { name: name === 'spending' ? /^It's spending/ : /^Don't count/ });

async function open(kind: 'spending' | 'count', i = 0) {
  const button = cardButtons(kind)[i];
  expect(button, `the "${kind === 'spending' ? "It's spending" : "Don't count"}" button of held row ${i + 1}`).toBeDefined();
  act(() => button!.focus());
  fireEvent.click(button!);
  await settle();
  return button!;
}
async function pick(label: 'Category' | 'Subcategory', option: string) {
  fireEvent.click(inDialog().getByRole('combobox', { name: label }));
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: option }));
  await settle();
}
async function fill(kind: 'spending' | 'count') {
  await open(kind);
  if (kind === 'spending') await pick('Category', 'Food');
  else type('paid in cash');
}
async function press() {
  fireEvent.click(save());
  await settle();
}
const toast = () => document.querySelector('.toast');
const toastWords = () => plain(toast()?.textContent ?? '');
const redDot = () => document.querySelector('.toast .toast-dot-failed');

const KINDS = ['spending', 'count'] as const;

describe('held row: which rows have the buttons', () => {
  it.each([
    ['done', HELD],
    ['done and can_load false', { ...HELD, can_load: false }],
    ['failed', failedLoad('bank_down', { held: [ROW] })],
  ])('%s: a no_second_side row has both', async (_name, load) => {
    await show(load);
    expect(cardButtons('spending')).toHaveLength(1);
    expect(cardButtons('count')).toHaveLength(1);
  });

  it.each(['second_side_late', 'sides_differ', 'not_in_a_month', 'debt_over', 'other'])('%s has text only', async (why) => {
    await show({ ...HELD, held: [{ ...ROW, reason: why }] });
    expect(page()).toContain(`${SUM} on 9 Jan, Blue card`);
    expect(cardButtons('spending')).toHaveLength(0);
    expect(cardButtons('count')).toHaveLength(0);
  });

  it('of two rows only the one with no second side has them', async () => {
    await show({ ...HELD, held: [{ ...SECOND, reason: 'other' }, ROW] });
    expect(cardButtons('spending')).toHaveLength(1);
    expect(cardButtons('count')).toHaveLength(1);
    expect(cardButtons('spending')[0]?.closest('li')).toHaveTextContent('9 Jan');
  });
});

describe('held row: a transfer that waits for rows', () => {
  const WAITING = { ...HELD, held: [{ ...ROW, reason: 'waits_for_rows' }] };

  it('has both buttons', async () => {
    await show(WAITING);
    expect(cardButtons('spending')).toHaveLength(1);
    expect(cardButtons('count')).toHaveLength(1);
  });

  it.each([
    ['spending', "It's spending", '/spending', { category: 'Food', subcategory: null }],
    ['count', "Don't count this transaction", '/not-counted', { note: 'paid in cash' }],
  ] as const)('%s: the window opens from it and saves', async (kind, title, route, body) => {
    await show(WAITING);
    await fill(kind);
    expect(dialog()).toHaveAccessibleName(title);
    post = answers(SAVED);
    await press();
    expect(posts()).toEqual([{ url: PATH + route, method: 'POST', body }]);
  });
});

describe("held row: the bank's comment in the windows", () => {
  it.each(KINDS)('%s: in quotes, and no quotes for a row without one', async (kind) => {
    await show({ ...HELD, held: [{ ...ROW, comment: 'For the vet, Rex' }, SECOND] });
    await open(kind, 0);
    expect(words()).toContain(`${plain(LINE)}“For the vet, Rex”`);
    fireEvent.click(inDialog().getByRole('button', { name: 'Cancel' }));
    await settle();
    await open(kind, 1);
    expect(words()).toContain('Another transfer');
    expect(words()).not.toMatch(/[“”"]/);
  });
});

describe('held row: the windows', () => {
  it("It's spending: title, line, fields, Save off until a category is chosen", async () => {
    await show();
    await open('spending');
    expect(dialog()).toHaveAccessibleName("It's spending");
    expect(words()).toContain(plain(LINE));
    expect(inDialog().getByRole('combobox', { name: 'Category' })).toBeInTheDocument();
    expect(inDialog().getByRole('combobox', { name: 'Subcategory' })).toBeInTheDocument();
    expect(inDialog().getByRole('button', { name: 'Cancel' })).toBeEnabled();
    expect(save()).toBeDisabled();
    await pick('Category', 'Food');
    expect(save()).toBeEnabled();
    expect(posts()).toHaveLength(0);
  });

  it("Don't count: title, line, reason, the note, Save off until a reason", async () => {
    await show();
    await open('count');
    expect(dialog()).toHaveAccessibleName("Don't count this transaction");
    expect(words()).toContain(plain(LINE));
    expect(words()).toContain('It is saved, but it stays out of every total.');
    expect(words()).not.toContain('You can undo it');
    expect(inDialog().queryByRole('combobox')).toBeNull();
    expect(inDialog().getByRole('button', { name: 'Cancel' })).toBeEnabled();
    expect(reason()).toHaveValue('');
    expect(save()).toBeDisabled();
    type('   ');
    expect(save()).toBeDisabled();
    type('x');
    expect(save()).toBeEnabled();
  });

  it('the reason takes 200 characters and no more', async () => {
    await show();
    await open('count');
    expect(reason()).toHaveAttribute('maxlength', '200');
    post = answers(SAVED);
    type('a'.repeat(200));
    await press();
    expect(posts().map((c) => c.body)).toEqual([{ note: 'a'.repeat(200) }]);
  });
});

describe('held row: what is sent', () => {
  it.each([
    ['with a subcategory', 'Groceries', 'Groceries'],
    ['without one', null, null],
  ])("It's spending %s", async (_name, chosen, sent) => {
    await show();
    await fill('spending');
    if (chosen) await pick('Subcategory', chosen);
    post = answers(SAVED);
    await press();
    expect(posts()).toEqual([{ url: PATH + '/spending', method: 'POST', body: { category: 'Food', subcategory: sent } }]);
  });

  it("Don't count sends the reason without the spaces around it", async () => {
    await show();
    await open('count');
    type('  paid in cash  ');
    post = answers(SAVED);
    await press();
    expect(posts()).toEqual([{ url: PATH + '/not-counted', method: 'POST', body: { note: 'paid in cash' } }]);
  });

  it.each(KINDS.flatMap((kind) => [[kind, 0] as const, [kind, 1] as const]))('two held rows, %s on row %i sends its id and shows its line', async (kind, i) => {
    await show({ ...HELD, held: [ROW, SECOND] });
    await open(kind, i);
    const row = [ROW, SECOND][i];
    expect(words()).toContain(plain(`${row.description} · −${row.amount} ₴ · ${row.day}`));
    if (kind === 'spending') await pick('Category', 'Fun');
    else type('x');
    post = answers(SAVED);
    await press();
    expect(posts().map((c) => c.url)).toEqual([`/api/bank-load/held/${encodeURIComponent(row.id)}/${kind === 'spending' ? 'spending' : 'not-counted'}`]);
  });

  it.each(KINDS)('two held rows: a screen reader can tell the %s buttons apart', async (kind) => {
    await show({ ...HELD, held: [ROW, SECOND] });
    const buttons = cardButtons(kind);
    expect(buttons).toHaveLength(2);
    const said = buttons.map((b) => {
      const ids = (b.getAttribute('aria-describedby') ?? '').split(' ');
      const described = ids.map((id) => document.getElementById(id)?.textContent ?? '').join(' ');
      return plain(`${b.getAttribute('aria-label') ?? b.textContent} ${described}`);
    });
    // by the amount or by what the row is called
    expect(said[0]).toMatch(/250\.00|Transfer to a card/);
    expect(said[1]).toMatch(/90\.00|Another transfer/);
  });
});

describe('held row: saved', () => {
  it.each([
    ['with a subcategory', 'spending', 'Groceries', `Saved: ${SUM} in Food, Groceries`],
    ['without one', 'spending', null, `Saved: ${SUM} in Food`],
    ['not counted', 'count', null, `Saved: ${SUM}, not counted`],
  ] as const)('%s: the window closes, the card takes the answer, the toast', async (_name, kind, sub, said) => {
    await show();
    await fill(kind);
    if (sub) await pick('Subcategory', sub);
    post = answers(SAVED);
    await press();
    expect(dialog()).toBeNull();
    expect(page()).not.toContain('not loaded');
    expect(cardButtons('spending')).toHaveLength(0);
    expect(toastWords()).toBe(plain(said));
    expect(redDot()).toBeNull();
  });

  it.each(KINDS)('%s: every other query is read again', async (kind) => {
    const client = await show();
    await fill(kind);
    expect(probe).toHaveBeenCalledTimes(1);
    post = answers(SAVED);
    await press();
    expect(probe).toHaveBeenCalledTimes(2);
    expect(client.getQueryState(['other'])?.isInvalidated).toBe(true);
  });
});

const card = () => screen.getByRole('region', { name: 'Bank load' });

describe('held row: the focus after an answer', () => {
  it.each(KINDS)('%s, saved: on the card, as its button is gone', async (kind) => {
    await show();
    await fill(kind);
    post = answers(SAVED);
    await press();
    expect(card()).toHaveFocus();
  });

  it.each([
    ['a load is going', 409, goingLoad()],
    ['not held', 404, SAVED],
  ] as const)('%s: on the card, also when it changes', async (detail, status, next) => {
    await show();
    await fill('count');
    post = answers({ detail }, status);
    get = answers(next);
    await press();
    expect(card()).toHaveFocus();
  });
});

describe('held row: a category that is gone', () => {
  it.each([
    ['the category', { categories: [{ category: 'Fun', subcategories: [] }] }, 'Choose…', false],
    ['the subcategory', { categories: [{ category: 'Food', subcategories: ['Cafe'] }] }, 'Food', true],
  ])('%s: the window shows what is left and sends nothing else', async (_name, left, shown, ready) => {
    await show();
    await fill('spending');
    await pick('Subcategory', 'Groceries');
    post = answers({ detail: 'other' }, 422);
    categories = left;
    await press();
    expect(inDialog().getByRole('combobox', { name: 'Category' })).toHaveTextContent(shown);
    expect(inDialog().getByRole('combobox', { name: 'Subcategory' })).toHaveTextContent('none');
    if (!ready) return expect(save()).toBeDisabled();
    await press();
    expect(posts()[1]!.body).toEqual({ category: 'Food', subcategory: null });
  });
});

describe('held row: refused', () => {
  it.each(KINDS)('%s, a load is going: the window closes, the state is read again, a red toast', async (kind) => {
    await show();
    await fill(kind);
    post = answers({ detail: 'a load is going' }, 409);
    get = answers(goingLoad());
    const asked = gets();
    await press();
    expect(dialog()).toBeNull();
    expect(gets()).toBe(asked + 1);
    expect(page()).toContain('Step 3 of 6');
    expect(toastWords()).toBe('Not saved, a load is going. Try again when it ends');
    expect(redDot()).not.toBeNull();
  });

  it.each(KINDS)('%s, not held: the window closes, the state is read again, a red toast', async (kind) => {
    await show();
    await fill(kind);
    post = answers({ detail: 'not held' }, 404);
    get = answers(SAVED);
    const asked = gets();
    await press();
    expect(dialog()).toBeNull();
    expect(gets()).toBe(asked + 1);
    expect(probe).toHaveBeenCalledTimes(2); // it was answered elsewhere, so the numbers have moved
    expect(page()).not.toContain('not loaded');
    expect(toastWords()).toBe('Not saved, this transaction is not waiting any more');
    expect(redDot()).not.toBeNull();
  });

  it.each([
    ['sides_differ', 'Its two sides do not match'],
    ['not_in_a_month', 'Its day is outside every month'],
    ['something_new', 'MoneyFlow could not place it'],
  ])('422 %s: the window stays with the words of the reason', async (code, said) => {
    await show();
    await fill('spending');
    post = answers({ detail: code }, 422);
    await press();
    expect(inDialog().getByRole('alert')).toHaveTextContent(`Not saved. ${said}`);
    expect(words()).not.toContain(code);
    expect(inDialog().getByRole('combobox', { name: 'Category' })).toHaveTextContent('Food');
    expect(save()).toBeEnabled();
    expect(toast()).toBeNull();
  });

  it("422 in Don't count: the window stays, the reason too", async () => {
    await show();
    await fill('count');
    post = answers({ detail: 'sides_differ' }, 422);
    await press();
    expect(inDialog().getByRole('alert')).toHaveTextContent('Not saved. Its two sides do not match');
    expect(reason()).toHaveValue('paid in cash');
  });

  it.each([
    ['503 no rate', answers({ detail: 'no rate' }, 503)],
    ['409 of a busy store', answers({ detail: 'busy' }, 409)],
    ['500', answers({ detail: 'boom' }, 500)],
  ])('%s: "Could not be saved, try again", the window stays', async (_name, refusal) => {
    await show();
    await fill('spending');
    post = refusal;
    await press();
    expect(inDialog().getByRole('alert')).toHaveTextContent('Could not be saved, try again');
    expect(words()).not.toMatch(/no rate|busy|boom/);
    expect(save()).toBeEnabled();
    expect(toast()).toBeNull();
  });

  it.each(KINDS)('%s on a copy: its words, the window stays', async (kind) => {
    await show();
    await fill(kind);
    post = answers({ detail: 'This is a copy, changes are off' }, 409);
    await press();
    expect(inDialog().getByRole('alert')).toHaveTextContent('This is a copy, changes are off');
    expect(words()).not.toContain('try again');
    expect(toast()).toBeNull();
  });

  it.each(KINDS)('%s, the answer is lost: the words, the state is read again, Save works again', async (kind) => {
    await show();
    await fill(kind);
    post = () => Promise.reject(new TypeError('Failed to fetch'));
    const asked = gets();
    await press();
    expect(inDialog().getByRole('alert')).toHaveTextContent('Could not be saved, try again');
    expect(gets()).toBe(asked + 1);
    expect(probe).toHaveBeenCalledTimes(2); // it may have been saved
    post = answers(SAVED);
    await press();
    expect(posts()).toHaveLength(2);
    expect(dialog()).toBeNull();
  });
});

describe('held row: while the window is open', () => {
  it.each(KINDS)('%s: a double press sends one request', async (kind) => {
    await show();
    await fill(kind);
    post = never;
    const button = save();
    fireEvent.click(button);
    fireEvent.click(button);
    await pass(1);
    fireEvent.click(button);
    await settle();
    expect(posts()).toHaveLength(1);
  });

  it.each(KINDS)('%s: it cannot be closed while it saves', async (kind) => {
    await show();
    await fill(kind);
    post = never;
    await press();
    expect(save()).toBeDisabled();
    expect(inDialog().getByRole('button', { name: 'Cancel' })).toBeDisabled();
    fireEvent.keyDown(document, { key: 'Escape' });
    fireEvent.click(document.querySelector('.modal-backdrop')!);
    await settle();
    expect(dialog()).not.toBeNull();
  });

  it.each(KINDS)('%s: a load that starts meanwhile does not close it', async (kind) => {
    const client = await show();
    await fill(kind);
    get = answers(goingLoad());
    await act(() => client.invalidateQueries({ queryKey: ['bank-load'], exact: true }));
    await settle();
    expect(screen.getByRole('progressbar')).toBeInTheDocument();
    expect(dialog()).not.toBeNull();
    if (kind === 'spending') expect(inDialog().getByRole('combobox', { name: 'Category' })).toHaveTextContent('Food');
    else expect(reason()).toHaveValue('paid in cash');
  });

  it.each([
    ['spending', 'Cancel'],
    ['spending', 'Escape'],
    ['count', 'Cancel'],
    ['count', 'Escape'],
  ] as const)('%s closed by %s: focus is back on the pressed button, nothing is sent', async (kind, how) => {
    await show({ ...HELD, held: [ROW, SECOND] });
    const button = await open(kind, 1);
    expect(dialog()).toContainElement(document.activeElement as HTMLElement);
    if (how === 'Cancel') fireEvent.click(inDialog().getByRole('button', { name: 'Cancel' }));
    else fireEvent.keyDown(document, { key: 'Escape' });
    await settle();
    expect(dialog()).toBeNull();
    expect(button).toHaveFocus();
    expect(posts()).toHaveLength(0);
  });
});
