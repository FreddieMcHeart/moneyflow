import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { Sidebar } from './Sidebar';
import { SIDEBAR_KEY } from '../sidebar';

const EXPECTED = [
  { name: 'This cycle', href: '/' },
  { name: 'Months', href: '/months' },
  { name: 'Transactions', href: '/transactions' },
  { name: 'Plan', href: '/plan' },
  { name: 'Categories', href: '/categories' },
];

describe('Sidebar', () => {
  it('is a navigation landmark with exactly 5 links to the 5 routes', () => {
    render(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>,
    );
    const nav = screen.queryByRole('navigation');
    expect(nav).toBeInTheDocument();
    const links = within(nav!).getAllByRole('link');
    expect(links).toHaveLength(5);
    expect(links.map((l) => l.getAttribute('href'))).toEqual(EXPECTED.map((e) => e.href));
  });

  it('names the links as in the design', () => {
    render(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>,
    );
    for (const { name, href } of EXPECTED) {
      expect(screen.queryByRole('link', { name })).toHaveAttribute('href', href);
    }
  });
  it('carries the chosen ?currency= on every link', () => {
    render(
      <MemoryRouter initialEntries={['/months?month=2026-12&currency=USD']}>
        <Sidebar />
      </MemoryRouter>,
    );
    const links = within(screen.getByRole('navigation')).getAllByRole('link');
    expect(links.map((l) => l.getAttribute('href'))).toEqual(EXPECTED.map((e) => `${e.href}?currency=USD`));
  });

  it('adds nothing for an unknown currency value', () => {
    render(
      <MemoryRouter initialEntries={['/?currency=EUR']}>
        <Sidebar />
      </MemoryRouter>,
    );
    const links = within(screen.getByRole('navigation')).getAllByRole('link');
    expect(links.map((l) => l.getAttribute('href'))).toEqual(EXPECTED.map((e) => e.href));
  });
});

// MF-30/T1 (red): collapse to an icon strip (spec rules 3, 4, 5, 7).
describe('Sidebar collapse (MF-30/T1)', () => {
  beforeEach(() => {
    localStorage.clear();
  });
  afterEach(() => {
    localStorage.clear();
    vi.unstubAllGlobals();
  });

  function renderIt(toReviewCount?: number) {
    return render(
      <MemoryRouter>
        <Sidebar toReviewCount={toReviewCount} />
      </MemoryRouter>,
    );
  }
  const aside = (c: HTMLElement) => c.querySelector('aside.sidebar') as HTMLElement;
  const storeCollapsed = () => localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: true, width: 224 }));

  it('open: exactly one button named "Collapse sidebar", aria-expanded true, aria-controls sidebar-nav, and the nav has that id', () => {
    renderIt();
    const buttons = screen.queryAllByRole('button', { name: 'Collapse sidebar' });
    expect(buttons).toHaveLength(1);
    expect(buttons[0]).toHaveAttribute('aria-expanded', 'true');
    expect(buttons[0]).toHaveAttribute('aria-controls', 'sidebar-nav');
    expect(screen.getByRole('navigation')).toHaveAttribute('id', 'sidebar-nav');
  });

  it('open by default: data-collapsed "false" and style --sidebar-w 224px', () => {
    const { container } = renderIt();
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    expect(aside(container).style.getPropertyValue('--sidebar-w')).toBe('224px');
  });

  it('a click collapses: data-collapsed "true", the button is named "Expand sidebar", aria-expanded false, focus stays on the same element', async () => {
    const { container } = renderIt();
    const before = screen.queryAllByRole('button', { name: 'Collapse sidebar' });
    expect(before).toHaveLength(1);
    const btn = before[0];
    await userEvent.click(btn);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    const after = screen.queryAllByRole('button', { name: 'Expand sidebar' });
    expect(after).toHaveLength(1);
    expect(after[0]).toBe(btn);
    expect(btn).toHaveAttribute('aria-expanded', 'false');
    expect(document.activeElement).toBe(btn);
  });

  it('a second click opens it again', async () => {
    const { container } = renderIt();
    const btn = screen.queryAllByRole('button', { name: 'Collapse sidebar' })[0];
    expect(btn).toBeDefined();
    await userEvent.click(btn);
    await userEvent.click(btn);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    expect(screen.queryAllByRole('button', { name: 'Collapse sidebar' })).toHaveLength(1);
  });

  it('collapsed state stored before render: the sidebar renders collapsed', () => {
    storeCollapsed();
    const { container } = renderIt();
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(screen.queryAllByRole('button', { name: 'Expand sidebar' })).toHaveLength(1);
  });

  it('collapsed: all 5 links keep their accessible names and "MoneyFlow" stays in the DOM, visually hidden', () => {
    storeCollapsed();
    const { container } = renderIt();
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    for (const { name } of EXPECTED) expect(screen.queryByRole('link', { name })).toBeInTheDocument();
    const brand = within(aside(container)).getByText('MoneyFlow');
    expect(brand.closest('.vh')).not.toBeNull();
  });

  it('collapsed with toReviewCount 3: the Transactions link name contains "3 to review", with a .cnt-dot and no .cnt badge', () => {
    storeCollapsed();
    const { container } = renderIt(3);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(screen.getByRole('link', { name: /Transactions/ })).toHaveAccessibleName(/3 to review/);
    expect(container.querySelector('.cnt-dot')).not.toBeNull();
    expect(container.querySelector('.nav-link .cnt')).toBeNull();
  });

  it('open with toReviewCount 3: the existing .cnt badge shows 3, no dot', () => {
    const { container } = renderIt(3);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    expect(container.querySelector('.nav-link .cnt')?.textContent).toBe('3');
    expect(container.querySelector('.cnt-dot')).toBeNull();
  });

  it('collapsed: the theme toggle is not inside .brand (it moves to the bottom group)', () => {
    storeCollapsed();
    const { container } = renderIt();
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(container.querySelectorAll('.sidebar [data-testid="theme-toggle"]')).toHaveLength(1);
    expect(container.querySelector('.brand [data-testid="theme-toggle"]')).toBeNull();
  });

  it('App: still exactly 2 theme toggles, open and collapsed', () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no network in tests')));
    const open = render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getAllByTestId('theme-toggle')).toHaveLength(2);
    expect(open.container.querySelector('aside.sidebar')).toHaveAttribute('data-collapsed', 'false');
    open.unmount();
    storeCollapsed();
    const closed = render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    expect(closed.container.querySelector('aside.sidebar')).toHaveAttribute('data-collapsed', 'true');
    expect(screen.getAllByTestId('theme-toggle')).toHaveLength(2);
  });
});
