// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { TransactionsScreen as TxData, TxRow } from '../api';
import metaMock from '../mocks/meta.json';
import { TransactionsScreen } from './Transactions';

// MF-43: on phones the Transactions rows show the amount without scrolling sideways.

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });

const row = (id: string, over: Partial<TxRow> = {}): TxRow => ({
  transaction_id: id,
  part: 0,
  date: '2099-01-02',
  description: 'Row ' + id,
  account: 'Main card',
  category: 'Food',
  subcategory: 'Groceries',
  amount: '-120.50',
  currency: 'UAH',
  amount_uah: null,
  mcc: null,
  editable: true,
  ruled: false, salary: false,
  ...over,
});

const DATA: TxData = {
  month: '2099-01',
  not_counted: [],
  to_review: [
    row('rv-1', { category: null, subcategory: null }),
    row('rv-2', { category: null, subcategory: null, mcc: '5411' }),
  ],
  groups: [
    {
      category: 'Food',
      subcategory: 'Groceries',
      count: 3,
      total: '-361.50',
      rows: [row('tx-1'), row('tx-2', { ruled: true }), row('tx-3', { account: '' })],
    },
  ],
};

function renderScreen() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/transactions']}>
        <TransactionsScreen />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const rowEl = async (id: string) => (await screen.findByText('Row ' + id)).closest('tr') as HTMLTableRowElement;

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
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith('/api/meta')) return Promise.resolve(json(metaMock));
      if (url.startsWith('/api/categories')) return Promise.resolve(json({ categories: [{ category: 'Food', subcategories: ['Groceries'] }] }));
      if (/^\/api\/transactions\/[^/]+\/history/.test(url)) return Promise.resolve(json([]));
      if (url.startsWith('/api/transactions')) return Promise.resolve(json(DATA));
      return Promise.reject(new Error('unexpected url ' + url));
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

// ---- app.css, read from disk (jsdom does not apply media queries); cwd is web/

const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

// splits a selector list on top-level commas and expands :is() / :where()
function selectors(list: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let from = 0;
  for (let i = 0; i < list.length; i++) {
    if (list[i] === '(') depth++;
    else if (list[i] === ')') depth--;
    else if (list[i] === ',' && depth === 0) {
      parts.push(list.slice(from, i));
      from = i + 1;
    }
  }
  parts.push(list.slice(from));
  return parts.flatMap((part) => {
    const s = part.trim().replace(/\s+/g, ' ');
    const open = /:(?:is|where)\(/.exec(s);
    if (!open) return [s];
    let end = open.index + open[0].length;
    for (let d = 1; d > 0 && end < s.length; end++) d += s[end] === '(' ? 1 : s[end] === ')' ? -1 : 0;
    return selectors(s.slice(open.index + open[0].length, end - 1)).flatMap((inner) =>
      selectors(s.slice(0, open.index) + inner + s.slice(end)),
    );
  });
}

type Rule = { sels: string[]; body: string; media: string };

function parse(src: string, media = ''): Rule[] {
  const out: Rule[] = [];
  let i = 0;
  while (i < src.length) {
    const open = src.indexOf('{', i);
    if (open < 0) break;
    const head = src.slice(i, open).trim();
    let end = open + 1;
    for (let d = 1; d > 0 && end < src.length; end++) d += src[end] === '{' ? 1 : src[end] === '}' ? -1 : 0;
    const inner = src.slice(open + 1, end - 1);
    if (head.startsWith('@media') || head.startsWith('@container')) out.push(...parse(inner, (media + ' ' + head).trim()));
    else if (!head.startsWith('@')) out.push({ sels: selectors(head), body: inner, media });
    i = end;
  }
  return out;
}

// MF-43 cards: up to 899px, since beside the sidebar there is no room for a table
const phoneRules = parse(css).filter((r) => /max-width:\s*899px/.test(r.media));

// the element a selector styles: its last compound, without the arguments of :not() and :has()
function subject(sel: string): string {
  let s = sel;
  while (/:(?:not|has)\([^()]*\)/.test(s)) s = s.replace(/:(?:not|has)\([^()]*\)/g, '');
  return s.split(/\s*[>+~]\s*(?![^[]*\])|\s+/).pop() ?? '';
}

// the last value of prop declared by any phone rule with a selector of this section that the test accepts
function last(section: string, accepts: (sel: string) => boolean, prop: string): string | undefined {
  const re = new RegExp('(?:^|[;\\s])' + prop + '\\s*:\\s*([^;]+)', 'g');
  return phoneRules
    .filter((r) => r.sels.some((s) => s.includes(section) && accepts(s)))
    .flatMap((r) => [...r.body.matchAll(re)].map((m) => m[1].trim()))
    .pop();
}

const SECTIONS = ['[aria-labelledby="tx-review"]', '[aria-labelledby^="tx-group-"]'];

describe('MF-43 phone rows', () => {
  it('the description text is inside .tx-desc and the "Edited" chip is in the same cell, outside .tx-desc', async () => {
    renderScreen();
    const text = await screen.findByText('Row tx-2');
    expect(text.closest('.tx-desc'), 'element with class tx-desc around the description').not.toBeNull();
    const chip = within(await rowEl('tx-2')).getByText('Edited');
    expect(chip.closest('td')).toBe(text.closest('td'));
    expect(chip.closest('.tx-desc')).toBeNull();
  });

  it('a to-review row with no MCC has its dash inside .tx-no-mcc; a row with an MCC has no .tx-no-mcc', async () => {
    renderScreen();
    const without = await rowEl('rv-1');
    const dash = without.querySelector('.tx-no-mcc');
    expect(dash, 'element with class tx-no-mcc in the row with no MCC').not.toBeNull();
    expect(dash).toHaveTextContent(/^—$/);
    expect((await rowEl('rv-2')).querySelector('.tx-no-mcc')).toBeNull();
  });

  it('the account cell has class col-account', async () => {
    renderScreen();
    expect(within(await rowEl('tx-1')).getByText('Main card').closest('td')).toHaveClass('col-account');
  });

  describe.each(SECTIONS)('app.css at max-width 899px, %s', (section) => {
    it('the body row is a grid', () => {
      const bodyRow = (s: string) => /^tr(?![\w-])/.test(subject(s)) && !subject(s).includes('.row-detail') && !s.includes('thead');
      expect(last(section, bodyRow, 'display'), 'display of the body row').toBe('grid');
    });

    it('the table head is hidden', () => {
      expect(last(section, (s) => /(?<![\w-])(thead|th)(?![\w-])/.test(s), 'display'), 'display of the table head').toBe('none');
    });

    it('.tx-edit-btn is not shown', () => {
      expect(last(section, (s) => subject(s).includes('.tx-edit-btn'), 'display'), 'display of .tx-edit-btn').toBe('none');
    });

    it('.tx-desc is clamped to 2 lines and breaks a long word', () => {
      const desc = (s: string) => subject(s).includes('.tx-desc');
      expect({
        clamp: last(section, desc, '-webkit-line-clamp'),
        overflow: last(section, desc, 'overflow'),
        wrap: last(section, desc, 'overflow-wrap'),
      }).toEqual({ clamp: '2', overflow: 'hidden', wrap: 'anywhere' });
    });

    it('the amount cell does not wrap', () => {
      const amount = (s: string) => /\.num(?![\w-])|^td.*:(last-child|last-of-type|nth-last-child\(1\))/.test(subject(s)) && !/^th(?![\w-])/.test(subject(s));
      expect(last(section, amount, 'white-space'), 'white-space of the amount cell').toBe('nowrap');
    });

    it('the description wraps, so the clamp has a second line to cut, and cannot widen its row', () => {
      const desc = (s: string) => subject(s).includes('.tx-desc');
      const cell = (s: string) => /^td:nth-child\(2\)$/.test(subject(s));
      expect({
        display: last(section, desc, 'display'),
        space: last(section, desc, 'white-space'),
        contain: last(section, cell, 'contain'),
      }).toEqual({ display: '-webkit-box', space: 'normal', contain: 'inline-size' });
    });

    it('a long account name wraps', () => {
      const account = (s: string) => /^td\.col-account$/.test(subject(s));
      expect({
        space: last(section, account, 'white-space'),
        wrap: last(section, account, 'overflow-wrap'),
      }).toEqual({ space: 'normal', wrap: 'anywhere' });
    });

    it('.tx-no-mcc is not shown', () => {
      expect(last(section, (s) => subject(s).includes('.tx-no-mcc'), 'display'), 'display of .tx-no-mcc').toBe('none');
    });
  });

  it('app.css no longer has --tx-under', () => {
    expect([...css.matchAll(/--tx-under/g)].length, 'uses of --tx-under').toBe(0);
  });

  it('no phone rule pins a first cell of the Transactions sections', () => {
    const firstCell = (s: string) => /:(first-child|first-of-type|nth-child\(1\))|\.col-date/.test(subject(s));
    const pinned = phoneRules
      .filter((r) => /position\s*:\s*sticky/.test(r.body))
      .flatMap((r) => r.sels)
      .filter((s) => SECTIONS.some((section) => s.includes(section)) && firstCell(s));
    expect(pinned, 'selectors with position: sticky').toEqual([]);
  });
});

describe('MF-43 regression', () => {
  it('a row with an empty account renders an empty account cell', async () => {
    renderScreen();
    const cells = (await rowEl('tx-3')).cells;
    expect(cells).toHaveLength(4);
    expect(cells[2]).toBeEmptyDOMElement();
  });

  it('a click on the row itself, not on the pencil, opens the "Change category" dialog', async () => {
    renderScreen();
    await userEvent.click(await rowEl('tx-1'));
    expect(await screen.findByRole('dialog', { name: 'Change category' })).toBeInTheDocument();
  });

  it('Enter on the focused row opens the "Change category" dialog', async () => {
    renderScreen();
    (await rowEl('tx-1')).focus();
    await userEvent.keyboard('{Enter}');
    expect(await screen.findByRole('dialog', { name: 'Change category' })).toBeInTheDocument();
  });
});
