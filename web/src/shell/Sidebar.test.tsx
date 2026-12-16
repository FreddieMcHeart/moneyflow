import { act, fireEvent, render, screen, within } from '@testing-library/react';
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

// MF-30/T2 (red): drag the sidebar edge to change its width (spec resize-handle rules).
if (typeof (globalThis as { PointerEvent?: unknown }).PointerEvent === 'undefined') {
  class PolyPointerEvent extends MouseEvent {
    pointerId: number;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 1;
    }
  }
  (globalThis as { PointerEvent?: unknown }).PointerEvent = PolyPointerEvent;
}
HTMLElement.prototype.setPointerCapture = () => {};
HTMLElement.prototype.releasePointerCapture = () => {};

describe('Sidebar resize handle (MF-30/T2)', () => {
  beforeEach(() => {
    localStorage.clear();
  });
  afterEach(() => {
    localStorage.clear();
  });

  function renderIt() {
    return render(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>,
    );
  }
  const aside = (c: HTMLElement) => c.querySelector('aside.sidebar') as HTMLElement;
  const sepOrNull = () => screen.queryByRole('separator');
  function sep(): HTMLElement {
    const s = sepOrNull();
    expect(s, 'separator present').toBeInTheDocument();
    return s as HTMLElement;
  }
  const stored = () => localStorage.getItem(SIDEBAR_KEY);
  const now = () => sep().getAttribute('aria-valuenow');

  it('open: a vertical separator named "Resize sidebar" with min 200, max 288, now 224', () => {
    renderIt();
    const s = sep();
    expect(s).toHaveAttribute('aria-orientation', 'vertical');
    expect(s).toHaveAccessibleName('Resize sidebar');
    expect(s).toHaveAttribute('aria-valuemin', '200');
    expect(s).toHaveAttribute('aria-valuemax', '288');
    expect(s).toHaveAttribute('aria-valuenow', '224');
    expect(s).toHaveAttribute('tabindex', '0');
  });

  it('collapsed: no separator', () => {
    localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: true, width: 224 }));
    renderIt();
    expect(screen.queryByRole('separator')).toBeNull();
    expect(screen.queryAllByRole('button', { name: 'Expand sidebar' })).toHaveLength(1);
  });

  it('ArrowRight widens by 8 (232) and stores it', () => {
    renderIt();
    fireEvent.keyDown(sep(), { key: 'ArrowRight' });
    expect(now()).toBe('232');
    expect(stored()).toBe('{"collapsed":false,"width":232}');
  });

  it('ArrowLeft narrows by 8 (216) and stores it', () => {
    renderIt();
    fireEvent.keyDown(sep(), { key: 'ArrowLeft' });
    expect(now()).toBe('216');
    expect(stored()).toBe('{"collapsed":false,"width":216}');
  });

  it('Home goes to 200 and stores it', () => {
    renderIt();
    fireEvent.keyDown(sep(), { key: 'Home' });
    expect(now()).toBe('200');
    expect(stored()).toBe('{"collapsed":false,"width":200}');
  });

  it('End goes to 288 and stores it', () => {
    renderIt();
    fireEvent.keyDown(sep(), { key: 'End' });
    expect(now()).toBe('288');
    expect(stored()).toBe('{"collapsed":false,"width":288}');
  });

  it('ArrowRight at 288 stays 288', () => {
    localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: false, width: 288 }));
    renderIt();
    expect(now()).toBe('288');
    fireEvent.keyDown(sep(), { key: 'ArrowRight' });
    expect(now()).toBe('288');
  });

  it('pointer drag: pointermove to 400 clamps to 288 on the aside, nothing stored until pointerup', () => {
    const { container } = renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 0 });
    fireEvent.pointerMove(s, { clientX: 400, pointerId: 1 });
    expect(now()).toBe('288');
    expect(aside(container).style.getPropertyValue('--sidebar-w')).toBe('288px');
    expect(stored()).toBeNull();
  });

  it('pointerup stores {"collapsed":false,"width":288}', () => {
    renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 0 });
    fireEvent.pointerMove(s, { clientX: 400, pointerId: 1 });
    fireEvent.pointerUp(s, { clientX: 400, pointerId: 1 });
    expect(stored()).toBe('{"collapsed":false,"width":288}');
    expect(now()).toBe('288');
  });

  it('pointermove to clientX 10 clamps to 200', () => {
    renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 0 });
    fireEvent.pointerMove(s, { clientX: 10, pointerId: 1 });
    expect(now()).toBe('200');
  });

  it('pointercancel restores the stored width (224) and stores nothing', () => {
    const { container } = renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 0 });
    fireEvent.pointerMove(s, { clientX: 400, pointerId: 1 });
    expect(now()).toBe('288');
    fireEvent.pointerCancel(s, { pointerId: 1 });
    expect(now()).toBe('224');
    expect(aside(container).style.getPropertyValue('--sidebar-w')).toBe('224px');
    expect(stored()).toBeNull();
  });

  it('a right-button pointerdown does not start a drag', () => {
    renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 2 });
    fireEvent.pointerMove(s, { clientX: 400, pointerId: 1 });
    expect(now()).toBe('224');
  });

  it('a primary pointerdown prevents the default, so the drag selects no text', () => {
    renderIt();
    expect(fireEvent.pointerDown(sep(), { clientX: 224, pointerId: 1, button: 0 })).toBe(false);
  });

  it('a move and its release in one batch still store the moved width', () => {
    renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 0 });
    act(() => {
      s.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: 400, pointerId: 1 }));
      s.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: 400, pointerId: 1 }));
    });
    expect(stored()).toBe('{"collapsed":false,"width":288}');
    expect(now()).toBe('288');
  });

  it('a remount reads the stored width', () => {
    localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: false, width: 260 }));
    const { container } = renderIt();
    expect(now()).toBe('260');
    expect(aside(container).style.getPropertyValue('--sidebar-w')).toBe('260px');
  });
});
