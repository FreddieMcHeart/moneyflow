import { NavLink } from 'react-router-dom';
import { NavIcon, type NavIconName } from './icons';
import { ThemeToggle } from './ThemeToggle';
import { navClass, useCurrencyQuery } from './nav';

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
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="logo" aria-hidden="true">
          MF
        </span>
        MoneyFlow
        <ThemeToggle />
      </div>
      <nav aria-label="Main" className="nav-list">
        {ITEMS.map((i) => (
          <NavLink key={i.to} to={i.to + query} end={i.to === '/'} className={navClass}>
            <NavIcon name={i.icon} />
            {i.name}
            {i.to === '/transactions' && toReviewCount > 0 ? (
              <span className="k">
                <span className="cnt">{toReviewCount}</span>
              </span>
            ) : null}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
