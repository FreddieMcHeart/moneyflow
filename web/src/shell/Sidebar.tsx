import type { CSSProperties } from 'react';
import { NavLink } from 'react-router-dom';
import { ChevronLeftIcon, NavIcon, PanelIcon, type NavIconName } from './icons';
import { ThemeToggle } from './ThemeToggle';
import { navClass, useCurrencyQuery } from './nav';
import { useSidebar } from '../sidebar';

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
  const [{ collapsed, width }, { setCollapsed }] = useSidebar();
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
    </aside>
  );
}
