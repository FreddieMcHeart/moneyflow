import { NavLink } from 'react-router-dom';
import { NavIcon, type NavIconName } from './icons';
import { navClass, useCurrencyQuery } from './nav';

const ITEMS: { name: string; to: string; icon: NavIconName }[] = [
  { name: 'This cycle', to: '/', icon: 'cycle' },
  { name: 'Months', to: '/months', icon: 'months' },
  { name: 'Transactions', to: '/transactions', icon: 'transactions' },
  { name: 'Plan', to: '/plan', icon: 'plan' },
  { name: 'Categories', to: '/categories', icon: 'categories' },
  { name: 'Accounts', to: '/accounts', icon: 'accounts' },
];

export type MobileTabBarProps = { toReviewCount?: number };

export function MobileTabBar({ toReviewCount = 0 }: MobileTabBarProps) {
  const query = useCurrencyQuery();
  return (
    <nav aria-label="Tabs" className="tabbar">
      {ITEMS.map((i) => (
        <NavLink key={i.to} to={i.to + query} end={i.to === '/'} className={navClass}>
          <NavIcon name={i.icon} />
          {i.name}
          {i.to === '/transactions' && toReviewCount > 0 ? <span className="tab-dot">{toReviewCount}</span> : null}
        </NavLink>
      ))}
    </nav>
  );
}
