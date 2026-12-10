import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import cycle from '../mocks/cycle.json';
import App from '../App';
import { CurrencyToggle } from './CurrencyToggle';
import { MobileTabBar } from './MobileTabBar';
import { Sidebar } from './Sidebar';

afterEach(() => vi.unstubAllGlobals());

describe('shell has no write controls (Categories and Plan are the pages that edit (MF-17, MF-19))', () => {
  it('renders no form, text input or write-named button (and does render the shell)', async () => {
    // / renders the real This cycle screen: serve its mock so the page, not an error state, is checked
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(
          String(input).startsWith('/api/cycle')
            ? new Response(JSON.stringify(cycle), { status: 200, headers: { 'content-type': 'application/json' } })
            : new Response('{}', { status: 404 }),
        ),
      ),
    );
    const { container } = render(
      <MemoryRouter initialEntries={['/']}>
        <Sidebar />
        <CurrencyToggle />
        <MobileTabBar />
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { level: 1, name: / cycle$/ })).toBeInTheDocument();
    // positive control: the shell is really there, so the absences below mean something
    expect(screen.queryAllByRole('navigation').length).toBeGreaterThanOrEqual(1);
    expect(screen.queryAllByRole('button', { name: /USD/ }).length).toBeGreaterThanOrEqual(1);

    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input[type="text"], input:not([type]), textarea')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(screen.queryAllByRole('button', { name: /save|delete|edit|add|new|change/i })).toHaveLength(0);
  });
});
