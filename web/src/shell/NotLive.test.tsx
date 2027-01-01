import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import type { Meta } from '../api';
import { NotLive } from './NotLive';

const LIVE = 'https://live.example.test';
const SINCE = '2026-01-02T03:04:05Z';
const WORDS = 'Copy, read only';
const NOTE = 'Changes are off.';
const LINK = 'Open the live app';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('MF-53/T3 NotLive', () => {
  it.each([null, undefined])('1: with the mark %s it renders nothing', (mark) => {
    const { container } = render(<NotLive mark={mark} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('2: a mark with an address shows the words, the note and the link', () => {
    render(<NotLive mark={{ live_at: LIVE, since: SINCE }} />);
    const bar = screen.queryByRole('status');
    expect(bar).toBeInTheDocument();
    expect(bar).toHaveClass('copy-bar');
    expect(bar?.querySelector('.copy-bar-title')).toHaveTextContent(WORDS);
    expect(bar?.querySelector('.copy-bar-note')).toHaveTextContent(NOTE);
    const link = screen.getByRole('link', { name: LINK });
    expect(link).toHaveClass('copy-bar-link');
    expect(link).toHaveAttribute('href', LIVE);
  });

  it('3: a mark without an address shows the words and the note, and no link', () => {
    render(<NotLive mark={{ live_at: null, since: SINCE }} />);
    const bar = screen.queryByRole('status');
    expect(bar).toBeInTheDocument();
    expect(bar).toHaveTextContent(WORDS);
    expect(bar).toHaveTextContent(NOTE);
    expect(screen.queryByRole('link')).toBeNull();
    expect(screen.queryByText(LINK)).toBeNull();
  });
});

const meta = (not_live: Meta['not_live']): Meta => ({
  months: [],
  open_month: null,
  categories: [],
  to_review_count: 7,
  today: '2026-01-15',
  category_colours: {},
  waiting_salaries: [],
  months_by: 'salary',
  not_live,
});

// /api/meta answers (or fails, for null); every other request fails
function appAt(path: string, answer: Meta | null) {
  const fetchFn = vi.fn((input: RequestInfo | URL) =>
    answer && String(input).includes('/api/meta')
      ? Promise.resolve(new Response(JSON.stringify(answer), { status: 200, headers: { 'content-type': 'application/json' } }))
      : Promise.reject(new Error('no network in tests')),
  );
  vi.stubGlobal('fetch', fetchFn);
  const view = render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return { ...view, fetchFn };
}

describe('MF-53/T3 the sign in App', () => {
  it.each(['/', '/months', '/transactions', '/plan', '/categories', '/accounts'])(
    '4: %s of a copy shows the sign once, right before .app',
    async (path) => {
      const { container } = appAt(path, meta({ live_at: LIVE, since: SINCE }));
      // the status role is shared with other parts of the screens, so wait for the words
      await screen.findByText(WORDS);
      const bars = container.querySelectorAll('.copy-bar');
      expect(bars).toHaveLength(1);
      expect(bars[0]).toHaveAttribute('role', 'status');
      expect(bars[0]?.nextElementSibling).toHaveClass('app');
    },
  );

  it('5: a database that is not a copy (not_live: null) shows no sign', async () => {
    const { container } = appAt('/', meta(null));
    // the review count comes from /api/meta, so the answer has arrived
    expect((await screen.findAllByText('7')).length).toBeGreaterThan(0);
    expect(container.querySelector('.copy-bar')).toBeNull();
    expect(screen.queryByText(WORDS)).toBeNull();
  });

  it('5: a failed /api/meta shows no sign', async () => {
    const { container, fetchFn } = appAt('/', null);
    const calls = () => fetchFn.mock.calls.filter(([u]) => String(u).includes('/api/meta')).length;
    // the first try and 3 retries (1 s, 2 s, 4 s): after the 4th the query has failed
    await waitFor(() => expect(calls()).toBe(4), { timeout: 10000 });
    expect(container.querySelector('.copy-bar')).toBeNull();
    expect(screen.queryByText(WORDS)).toBeNull();
  }, 15000);
});
