import { useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react';
import { NavLink } from 'react-router-dom';
import { ChevronLeftIcon, NavIcon, PanelIcon, type NavIconName } from './icons';
import { ThemeToggle } from './ThemeToggle';
import { navClass, useCurrencyQuery } from './nav';
import { clampWidth, SIDEBAR_MAX, SIDEBAR_MIN, useSidebar } from '../sidebar';

const ITEMS: { name: string; to: string; icon: NavIconName }[] = [
  { name: 'This cycle', to: '/', icon: 'cycle' },
  { name: 'Months', to: '/months', icon: 'months' },
  { name: 'Transactions', to: '/transactions', icon: 'transactions' },
  { name: 'Plan', to: '/plan', icon: 'plan' },
  { name: 'Categories', to: '/categories', icon: 'categories' },
];

export type SidebarProps = { toReviewCount?: number };

export function Sidebar({ toReviewCount = 0 }: SidebarProps) {
  const query = useCurrencyQuery();
  const [{ collapsed, width: storedWidth }, { setCollapsed, setWidth }] = useSidebar();
  const [dragWidth, setDragWidth] = useState<number | null>(null);
  const drag = useRef<{ x: number; w: number; now: number | null } | null>(null);
  const width = dragWidth ?? storedWidth;
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { x: e.clientX, w: storedWidth, now: null };
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    // the ref, not dragWidth: pointerup can arrive before this move re-renders
    drag.current.now = clampWidth(drag.current.w + e.clientX - drag.current.x);
    setDragWidth(drag.current.now);
  };
  const onPointerUp = () => {
    if (drag.current && drag.current.now !== null) setWidth(drag.current.now);
    drag.current = null;
    setDragWidth(null);
  };
  const onPointerCancel = () => {
    drag.current = null;
    setDragWidth(null);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const next =
      e.key === 'ArrowRight' ? storedWidth + 8 : e.key === 'ArrowLeft' ? storedWidth - 8 : e.key === 'Home' ? SIDEBAR_MIN : e.key === 'End' ? SIDEBAR_MAX : null;
    if (next === null) return;
    e.preventDefault();
    setWidth(next);
  };
  return (
    <aside className="sidebar" data-collapsed={collapsed} style={{ '--sidebar-w': width + 'px' } as CSSProperties}>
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
                  <span className="cnt">{toReviewCount}</span>
                </span>
              ) : null}
            </NavLink>
          );
        })}
      </nav>
      <div className="sidebar-bottom">
        {collapsed ? <ThemeToggle /> : null}
        <div className="sidebar-divider" />
        <button
          type="button"
          className="sidebar-toggle"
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
      </div>
      {collapsed ? null : (
        <div
          className="sidebar-resize"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize sidebar"
          aria-valuemin={SIDEBAR_MIN}
          aria-valuemax={SIDEBAR_MAX}
          aria-valuenow={width}
          tabIndex={0}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerCancel}
          onKeyDown={onKeyDown}
        />
      )}
    </aside>
  );
}
