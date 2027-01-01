import '@testing-library/jest-dom/vitest';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import accounts from './mocks/accounts.json';
import cashEdits from './mocks/cash-edits.json';
import categories from './mocks/categories.json';
import cycle from './mocks/cycle.json';
import meta from './mocks/meta.json';
import months from './mocks/months.json';
import plan from './mocks/plan.json';
import transactions from './mocks/transactions.json';
import transfers from './mocks/transfers.json';
import { resetSignIn } from './signIn';
import { NO_BANK } from './test/bankLoad';

// The app version the server gives, as the last thing on every page (the phone's place for it).

const DATA: Record<string, unknown> = {
  '/api/accounts': accounts,
  '/api/bank-load': NO_BANK,
  '/api/cash-edits': cashEdits,
  '/api/categories': categories,
  '/api/cycle': cycle,
  '/api/months': months,
  '/api/plan': plan,
  '/api/transactions': transactions,
  '/api/transfers': transfers,
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

/** What /api/meta answers; a number is a refusal with that status. */
let metaAnswer: object | number = {};
let asked: string[] = [];

beforeEach(() => {
  resetSignIn();
  localStorage.clear();
  asked = [];
  metaAnswer = { ...meta, version: '9.8.7' };
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input).split('?')[0] as string;
    asked.push(path);
    if (path === '/api/meta') return typeof metaAnswer === 'number' ? json({ detail: 'refused' }, metaAnswer) : json(metaAnswer);
    if (path.endsWith('/history')) return json([]);
    return path in DATA ? json(DATA[path]) : json({ detail: 'not found' }, 404);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Renders the app on a route and waits until the page's own heading is there. */
async function open(path: string, heading: string) {
  const view = render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  await screen.findByRole('heading', { level: 1, name: heading });
  return view.container.querySelector('main.main') as HTMLElement;
}

const PAGES = [
  { path: '/categories', heading: 'Categories' },
  { path: '/plan', heading: 'Plan' },
];

describe('App version line', () => {
  it.each(PAGES)('$path: the last child of main is p.app-version with "Version 9.8.7"', async ({ path, heading }) => {
    const main = await open(path, heading);
    await waitFor(() => expect(main.lastElementChild).toHaveClass('app-version'));
    expect(main.lastElementChild!.tagName).toBe('P');
    expect(main.lastElementChild!.textContent).toBe('Version 9.8.7');
    expect(main.querySelectorAll('.app-version')).toHaveLength(1);
  });

  it('no .app-version anywhere when /api/meta fails', async () => {
    metaAnswer = 404;
    await open('/categories', 'Categories');
    await waitFor(() => expect(asked).toContain('/api/meta'));
    // let the refusal reach the page
    await act(() => new Promise((done) => setTimeout(done, 50)));
    expect(document.querySelector('.app-version')).toBeNull();
  });

  it('no .app-version anywhere when the answer has no version', async () => {
    const without: Record<string, unknown> = { ...meta };
    delete without.version;
    metaAnswer = without;
    await open('/categories', 'Categories');
    // the to-review badge shows that the answer has arrived
    await within(screen.getByRole('navigation', { name: 'Tabs' })).findByText(String(meta.to_review_count));
    expect(document.querySelector('.app-version')).toBeNull();
  });
});
