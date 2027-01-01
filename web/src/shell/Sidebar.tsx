import { useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { ChevronLeftIcon, NavIcon, PanelIcon, type NavIconName } from './icons';
import { ThemeToggle } from './ThemeToggle';
import { navClass, useCurrencyQuery } from './nav';
import { dragTarget, SIDEBAR_COLLAPSED, SIDEBAR_MAX, SIDEBAR_MIN, useSidebar, type DragStart, type DragTarget } from '../sidebar';

const ITEMS: { name: string; to: string; icon: NavIconName }[] = [
  { name: 'This cycle', to: '/', icon: 'cycle' },
  { name: 'Months', to: '/months', icon: 'months' },
  { name: 'Transactions', to: '/transactions', icon: 'transactions' },
  { name: 'Plan', to: '/plan', icon: 'plan' },
  { name: 'Categories', to: '/categories', icon: 'categories' },
  { name: 'Accounts', to: '/accounts', icon: 'accounts' },
];

// `waiting`: how many wait for a role; left out for a person with no People page.
export type SidebarProps = { toReviewCount?: number; waiting?: number; balances?: ReactNode; version?: string };

export function Sidebar({ toReviewCount = 0, waiting, balances, version }: SidebarProps) {
  const query = useCurrencyQuery();
  const [{ collapsed: storedCollapsed, width: storedWidth }, { setCollapsed, setWidth }] = useSidebar();
  const [preview, setPreview] = useState<DragTarget | null>(null);
  const drag = useRef<{ start: DragStart; x: number; openWidth: number; target: DragTarget | null; pointerId: number; hadFocus: boolean } | null>(null);
  const handleRef = useRef<HTMLDivElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const pendingFocus = useRef<'toggle' | 'handle' | null>(null);
  // focus moves after the post-release render: the handle has no tabIndex while the preview is collapsed
  useLayoutEffect(() => {
    const p = pendingFocus.current;
    if (!p) return;
    pendingFocus.current = null;
    (p === 'toggle' ? toggleRef.current : handleRef.current)?.focus();
  });
  const collapsed = preview ? preview.collapsed : storedCollapsed;
  const width = preview && !preview.collapsed ? preview.width : storedWidth;
  const resizing = preview !== null && !preview.collapsed && !storedCollapsed;
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 || drag.current) return;
    pendingFocus.current = null;
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { start: storedCollapsed ? 'collapsed' : 'open', x: e.clientX, openWidth: storedWidth, target: null, pointerId: e.pointerId, hadFocus: document.activeElement === e.currentTarget };
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.pointerId !== e.pointerId) return;
    // the ref, not preview state: pointerup can arrive before this move re-renders
    d.target = dragTarget(d.start, (d.start === 'open' ? d.openWidth : SIDEBAR_COLLAPSED) + e.clientX - d.x, d.openWidth);
    setPreview(d.target);
  };
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.pointerId !== e.pointerId) return;
    if (d.target) {
      if (d.hadFocus) pendingFocus.current = d.target.collapsed ? 'toggle' : 'handle';
      if (d.target.collapsed) {
        if (d.start === 'open') setCollapsed(true);
      } else if (d.start === 'open') setWidth(d.target.width);
      else setCollapsed(false);
    }
    drag.current = null;
    setPreview(null);
  };
  const onPointerCancel = (e: PointerEvent<HTMLDivElement>) => {
    if (drag.current && drag.current.pointerId !== e.pointerId) return;
    if (drag.current?.hadFocus && drag.current.target) pendingFocus.current = 'handle';
    drag.current = null;
    setPreview(null);
  };
  const onLostPointerCapture = (e: PointerEvent<HTMLDivElement>) => {
    if (drag.current?.pointerId === e.pointerId) onPointerCancel(e);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const next =
      e.key === 'ArrowRight' ? storedWidth + 8 : e.key === 'ArrowLeft' ? storedWidth - 8 : e.key === 'Home' ? SIDEBAR_MIN : e.key === 'End' ? SIDEBAR_MAX : null;
    if (next === null) return;
    e.preventDefault();
    setWidth(next);
  };
  return (
    <aside className="sidebar" data-collapsed={collapsed} data-resizing={resizing} style={{ '--sidebar-w': width + 'px' } as CSSProperties}>
      <div className="brand">
        <span className="logo" aria-hidden="true">
          MF
        </span>
        <span className={collapsed ? 'vh' : undefined}>MoneyFlow</span>
        {collapsed ? null : <ThemeToggle />}
      </div>
      <nav id="sidebar-nav" aria-label="Main" className="nav-list">
        {ITEMS.map((i) => {
          const review = i.to === '/transactions' && toReviewCount > 0;
          return (
            <NavLink key={i.to} to={i.to + query} end={i.to === '/'} className={navClass}>
              <NavIcon name={i.icon} />
              {collapsed ? <span className="vh">{i.name}</span> : i.name}
              {review && collapsed ? (
                <>
                  <span className="cnt-dot" aria-hidden="true" />
                  <span className="vh">{toReviewCount} to review</span>
                </>
              ) : null}
              {review && !collapsed ? (
                <span className="k">
                  <span className="cnt chip-count-accent">{toReviewCount}</span>
                </span>
              ) : null}
            </NavLink>
          );
        })}
      </nav>
      {collapsed ? null : balances}
      <div className="sidebar-bottom">
        {collapsed ? <ThemeToggle /> : null}
        <div className="sidebar-divider" />
        {waiting === undefined ? null : (
          <NavLink to={'/people' + query} className={navClass}>
            <NavIcon name="people" />
            {collapsed ? <span className="vh">People</span> : 'People'}
            {waiting > 0 && collapsed ? (
              <>
                <span className="cnt-dot" aria-hidden="true" />
                <span className="vh">{waiting} waiting</span>
              </>
            ) : null}
            {waiting > 0 && !collapsed ? (
              <span className="k">
                <span className="cnt">{waiting}</span>
              </span>
            ) : null}
          </NavLink>
        )}
        <button
          type="button"
          ref={toggleRef}
          className="btn sidebar-toggle"
          aria-expanded={!collapsed}
          aria-controls="sidebar-nav"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          onClick={() => setCollapsed(!collapsed)}
        >
          <PanelIcon />
          {collapsed ? null : (
            <>
              <span>Collapse</span>
              <span className="chev">
                <ChevronLeftIcon />
              </span>
            </>
          )}
        </button>
        {version ? <p className="app-version"><span className={collapsed ? 'vh' : undefined}>Version </span>{version}</p> : null}
      </div>
      <div
        ref={handleRef}
        className="sidebar-resize"
        {...(collapsed
          ? { 'aria-hidden': true as const }
          : {
              role: 'separator',
              'aria-orientation': 'vertical' as const,
              'aria-label': 'Resize sidebar',
              'aria-valuemin': SIDEBAR_MIN,
              'aria-valuemax': SIDEBAR_MAX,
              'aria-valuenow': width,
              tabIndex: 0,
              onKeyDown,
            })}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerCancel}
        onLostPointerCapture={onLostPointerCapture}
      />
    </aside>
  );
}
