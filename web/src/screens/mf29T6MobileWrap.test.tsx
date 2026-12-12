import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DataTable } from '../components/DataTable';
import monthsUah from '../mocks/months.json';
import { MonthsScreen } from './Months';

// MF-29/T6 (red): a region that scrolls sideways must be keyboard-reachable (axe scrollable-region-focusable).
// The wrap is rendered by the shared DataTable, so the fix lives there and covers Months.
afterEach(() => vi.unstubAllGlobals());
beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({
    matches: false, media: '', onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined,
    addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false,
  }));
});

function expectScrollable(wrap: Element | null) {
  expect(wrap).not.toBeNull();
  expect(wrap).toHaveAttribute('tabindex', '0');
  expect(wrap).toHaveAttribute('role', 'region');
  expect((wrap as Element).getAttribute('aria-label') ?? '').not.toBe('');
}

describe('scroll wrap is focusable and named', () => {
  it('DataTable wrap has tabindex 0, role region and an aria-label', () => {
    const { container } = render(<DataTable columns={[{ key: 'a', label: 'A' }]} rows={[{ a: 'x' }]} />);
    expectScrollable(container.querySelector('.data-table-wrap'));
  });

  it('both Months tables (Overview and History) have a focusable, named wrap', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(JSON.stringify(monthsUah), { status: 200, headers: { 'content-type': 'application/json' } }))));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/months']}>
          <MonthsScreen />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(container.querySelectorAll('.data-table-wrap')).toHaveLength(2));
    container.querySelectorAll('.data-table-wrap').forEach((w) => expectScrollable(w));
    expect(screen.getAllByRole('region', { name: /\S/ }).length).toBeGreaterThanOrEqual(2);
  });
});
