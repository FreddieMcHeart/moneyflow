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
  { name: 'Accounts', href: '/accounts' },
];

describe('Sidebar', () => {
  it('is a navigation landmark with exactly 6 links to the 6 routes', () => {
    render(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>,
    );
    const nav = screen.queryByRole('navigation');
    expect(nav).toBeInTheDocument();
    const links = within(nav!).getAllByRole('link');
    expect(links).toHaveLength(6);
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

  it('collapsed: all 6 links keep their accessible names and "MoneyFlow" stays in the DOM, visually hidden', () => {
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

  it('collapsed: the handle is pointer-only', () => {
    localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: true, width: 224 }));
    renderIt();
    expect(screen.queryByRole('separator')).toBeNull();
    expect(document.querySelectorAll('.sidebar-resize')).toHaveLength(1);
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

  it('pointermove to clientX 10 collapses the preview (§10 rule 6), stores nothing', () => {
    const { container } = renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 0 });
    fireEvent.pointerMove(s, { clientX: 10, pointerId: 1 });
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(stored()).toBeNull();
  });

  it('pointermove from open 224 to clientX 150 clamps to 200 (§10 rule 6)', () => {
    renderIt();
    const s = sep();
    fireEvent.pointerDown(s, { clientX: 224, pointerId: 1, button: 0 });
    fireEvent.pointerMove(s, { clientX: 150, pointerId: 1 });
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

// MF-30/T3 (red): drag past the threshold to collapse or expand (spec §10 rules 2, 3, 4).
describe('Sidebar drag collapse and expand (MF-30/T3)', () => {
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
  const stored = () => localStorage.getItem(SIDEBAR_KEY);
  const store = (collapsed: boolean, width: number) => localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed, width }));
  function handle(): HTMLElement {
    const h = document.querySelector('.sidebar-resize');
    expect(h, 'handle present').not.toBeNull();
    return h as HTMLElement;
  }
  const down = (h: HTMLElement, x: number) => fireEvent.pointerDown(h, { clientX: x, pointerId: 1, button: 0 });
  const move = (h: HTMLElement, x: number) => fireEvent.pointerMove(h, { clientX: x, pointerId: 1 });
  const up = (h: HTMLElement, x: number) => fireEvent.pointerUp(h, { clientX: x, pointerId: 1 });

  it('open 224 -> edge 100 (below 112) -> release: collapsed stored, width unchanged', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224);
    move(h, 100);
    up(h, 100);
    expect(stored()).toBe('{"collapsed":true,"width":224}');
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
  });

  it('open 224 -> edge 150 (above 112) -> release: clamped width 200 stored, still open', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224);
    move(h, 150);
    up(h, 150);
    expect(stored()).toBe('{"collapsed":false,"width":200}');
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
  });

  it('collapsed (stored 224) -> edge 144 (the threshold) -> release: open stored, width unchanged', () => {
    store(true, 224);
    const { container } = renderIt();
    const h = handle();
    down(h, 64);
    move(h, 144);
    up(h, 144);
    expect(stored()).toBe('{"collapsed":false,"width":224}');
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
  });

  it('collapsed (stored 224) -> edge 143 (below 144) -> release: nothing stored', () => {
    store(true, 224);
    const raw = stored();
    const { container } = renderIt();
    const h = handle();
    down(h, 64);
    move(h, 143);
    up(h, 143);
    expect(stored()).toBe(raw);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
  });

  it('open -> below -> back above -> release: the open width is stored (crossing back follows the pointer)', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224);
    move(h, 100);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    move(h, 150);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    up(h, 150);
    expect(stored()).toBe('{"collapsed":false,"width":200}');
  });

  it('collapsed -> above -> back below -> release: nothing stored', () => {
    store(true, 224);
    const raw = stored();
    const { container } = renderIt();
    const h = handle();
    down(h, 64);
    move(h, 200);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    move(h, 100);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    up(h, 100);
    expect(stored()).toBe(raw);
  });

  it('cancel after a collapse preview: the preview reverts and nothing is stored', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224);
    move(h, 100);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    fireEvent.pointerCancel(h, { pointerId: 1 });
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    expect(stored()).toBeNull();
  });

  it('cancel after an expand preview from collapsed: the preview reverts and nothing is stored', () => {
    store(true, 224);
    const raw = stored();
    const { container } = renderIt();
    const h = handle();
    down(h, 64);
    move(h, 200);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    fireEvent.pointerCancel(h, { pointerId: 1 });
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(stored()).toBe(raw);
  });

  it('a press with no move, from collapsed: nothing stored, still collapsed', () => {
    store(true, 224);
    const raw = stored();
    const { container } = renderIt();
    const h = handle();
    down(h, 64);
    up(h, 64);
    expect(stored()).toBe(raw);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
  });

  it('data-collapsed flips mid-drag while storage is unchanged', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    move(h, 100);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(stored()).toBeNull();
  });

  it('the handle is the same element mid-drag, and its attributes follow the previewed state (§10 rule 4)', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224);
    move(h, 100);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(handle()).toBe(h);
    expect(h).toHaveAttribute('aria-hidden', 'true');
    expect(h).not.toHaveAttribute('role');
    expect(h).not.toHaveAttribute('tabindex');
    move(h, 150);
    expect(handle()).toBe(h);
    expect(h).toHaveAttribute('role', 'separator');
    expect(h).not.toHaveAttribute('aria-hidden');
  });

  it('the collapsed handle has no role, no tab stop, no aria-value*, no label, and aria-hidden="true"', () => {
    store(true, 224);
    renderIt();
    const h = handle();
    expect(h).toHaveAttribute('aria-hidden', 'true');
    for (const a of ['role', 'tabindex', 'aria-label', 'aria-orientation', 'aria-valuemin', 'aria-valuemax', 'aria-valuenow']) {
      expect(h, a).not.toHaveAttribute(a);
    }
    expect(h).toHaveClass('sidebar-resize');
  });

  it('a move and release in one batch still store the collapse target', () => {
    renderIt();
    const h = handle();
    down(h, 224);
    act(() => {
      h.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: 100, pointerId: 1 }));
      h.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: 100, pointerId: 1 }));
    });
    expect(stored()).toBe('{"collapsed":true,"width":224}');
  });

  it('a move and release in one batch from collapsed still store the open target', () => {
    store(true, 224);
    renderIt();
    const h = handle();
    down(h, 64);
    act(() => {
      h.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: 200, pointerId: 1 }));
      h.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: 200, pointerId: 1 }));
    });
    expect(stored()).toBe('{"collapsed":false,"width":224}');
  });
});

describe('MF-30/T3 review follow-ups', () => {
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
  const stored = () => localStorage.getItem(SIDEBAR_KEY);
  const handle = () => document.querySelector('.sidebar-resize') as HTMLElement;
  const down = (h: HTMLElement, x: number, pointerId = 1) => fireEvent.pointerDown(h, { clientX: x, pointerId, button: 0 });
  const move = (h: HTMLElement, x: number, pointerId = 1) => fireEvent.pointerMove(h, { clientX: x, pointerId });
  const up = (h: HTMLElement, x: number, pointerId = 1) => fireEvent.pointerUp(h, { clientX: x, pointerId });

  it('a focused handle dragged into collapse leaves focus on the toggle button', () => {
    renderIt();
    const h = handle();
    h.focus();
    expect(document.activeElement).toBe(h);
    down(h, 224);
    move(h, 100);
    up(h, 100);
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Expand sidebar' }));
  });

  it('a second pointer pressed during a drag does not replace the first drag', () => {
    renderIt();
    const h = handle();
    down(h, 224, 1);
    down(h, 300, 2);
    up(h, 300, 2);
    expect(stored()).toBeNull();
    move(h, 400, 1);
    up(h, 400, 1);
    expect(stored()).toBe('{"collapsed":false,"width":288}');
  });

  it('a pointerup from another pointerId is ignored: nothing stored, preview stays', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224, 1);
    move(h, 100, 1);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    up(h, 100, 2);
    expect(stored()).toBeNull();
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
  });

  it('lostpointercapture during a drag drops the preview and stores nothing', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224, 1);
    move(h, 100, 1);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    fireEvent.lostPointerCapture(h, { pointerId: 1 });
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    expect(stored()).toBeNull();
  });

  it('a pointermove from another pointerId does not move the preview', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224, 1);
    move(h, 100, 2);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    up(h, 224, 1);
    expect(stored()).toBeNull();
  });

  it('a focused handle whose drag is cancelled gets focus back', () => {
    const { container } = renderIt();
    const h = handle();
    h.focus();
    down(h, 224, 1);
    move(h, 100, 1);
    // a browser blurs the handle when the collapsed preview takes its tabIndex away; jsdom does not
    h.tabIndex = -1; // jsdom will not blur an element with no tabindex
    h.blur();
    expect(document.activeElement).toBe(document.body);
    fireEvent.pointerCancel(h, { pointerId: 1 });
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    expect(document.activeElement).toBe(h);
  });

  it('a focused handle whose capture is lost gets focus back', () => {
    renderIt();
    const h = handle();
    h.focus();
    down(h, 224, 1);
    move(h, 100, 1);
    h.tabIndex = -1; // jsdom will not blur an element with no tabindex
    h.blur();
    expect(document.activeElement).toBe(document.body);
    fireEvent.lostPointerCapture(h, { pointerId: 1 });
    expect(document.activeElement).toBe(h);
  });

  it('a pointercancel from another pointerId does not end the drag', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224, 1);
    move(h, 100, 1);
    fireEvent.pointerCancel(h, { pointerId: 2 });
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    up(h, 100, 1);
    expect(stored()).toBe('{"collapsed":true,"width":224}');
  });
});

// MF-30/T4 (red): data-resizing is "true" only while the edge follows the pointer of a drag that started open (spec §11 rule 2).
describe('MF-30/T4 data-resizing', () => {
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
  function handle(): HTMLElement {
    const h = document.querySelector('.sidebar-resize');
    expect(h, 'handle present').not.toBeNull();
    return h as HTMLElement;
  }
  const down = (h: HTMLElement, x: number) => fireEvent.pointerDown(h, { clientX: x, pointerId: 1, button: 0 });
  const move = (h: HTMLElement, x: number) => fireEvent.pointerMove(h, { clientX: x, pointerId: 1 });
  const up = (h: HTMLElement, x: number) => fireEvent.pointerUp(h, { clientX: x, pointerId: 1 });

  it('at rest "false"; "true" during an open drag above the threshold; "false" after pointerup', () => {
    const { container } = renderIt();
    expect(aside(container)).toHaveAttribute('data-resizing', 'false');
    const h = handle();
    down(h, 224);
    move(h, 200);
    expect(aside(container)).toHaveAttribute('data-resizing', 'true');
    up(h, 200);
    expect(aside(container)).toHaveAttribute('data-resizing', 'false');
  });

  it('open drag: "true" above the threshold, "false" once the edge goes below it (mid-drag)', () => {
    const { container } = renderIt();
    const h = handle();
    down(h, 224);
    move(h, 150);
    expect(aside(container)).toHaveAttribute('data-resizing', 'true');
    move(h, 100);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'true');
    expect(aside(container)).toHaveAttribute('data-resizing', 'false');
  });

  // passes at red (the attribute is never "true" today); to be proven by mutation
  it('a drag that starts collapsed and crosses the expand threshold stays "false" throughout', () => {
    localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: true, width: 224 }));
    const { container } = renderIt();
    const h = handle();
    expect(aside(container)).toHaveAttribute('data-resizing', 'false');
    down(h, 64);
    expect(aside(container)).toHaveAttribute('data-resizing', 'false');
    move(h, 200);
    expect(aside(container)).toHaveAttribute('data-collapsed', 'false');
    expect(aside(container)).toHaveAttribute('data-resizing', 'false');
    up(h, 200);
    expect(aside(container)).toHaveAttribute('data-resizing', 'false');
  });
});

describe('Sidebar app version', () => {
  beforeEach(() => {
    localStorage.clear();
  });
  afterEach(() => {
    localStorage.clear();
  });

  function renderIt(version?: string) {
    return render(
      <MemoryRouter>
        <Sidebar version={version} />
      </MemoryRouter>,
    );
  }
  const last = (c: HTMLElement) => c.querySelector('.sidebar-bottom')!.lastElementChild!;
  const storeCollapsed = () => localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: true, width: 224 }));

  it('open: the last child of .sidebar-bottom is p.app-version with "Version 9.8.7", after the Collapse button', () => {
    const { container } = renderIt('9.8.7');
    expect(last(container).tagName).toBe('P');
    expect(last(container)).toHaveClass('app-version');
    expect(last(container).textContent).toBe('Version 9.8.7');
    expect(last(container).previousElementSibling).toBe(screen.getByRole('button', { name: 'Collapse sidebar' }));
    expect(container.querySelectorAll('.app-version')).toHaveLength(1);
  });

  it('collapsed: the last child of .sidebar-bottom is p.app-version, the number only with "Version" for a screen reader', () => {
    storeCollapsed();
    const { container } = renderIt('9.8.7');
    expect(last(container).tagName).toBe('P');
    expect(last(container)).toHaveClass('app-version');
    expect(last(container).textContent).toBe('Version 9.8.7');
    expect(last(container).querySelector('.vh')!.textContent).toBe('Version ');
    expect(last(container).previousElementSibling).toBe(screen.getByRole('button', { name: 'Expand sidebar' }));
    expect(container.querySelectorAll('.app-version')).toHaveLength(1);
  });

  it('no version prop: no .app-version element, open and collapsed', () => {
    const open = renderIt();
    expect(open.container.querySelector('.app-version')).toBeNull();
    open.unmount();
    storeCollapsed();
    const closed = renderIt();
    expect(closed.container.querySelector('.app-version')).toBeNull();
  });
});
