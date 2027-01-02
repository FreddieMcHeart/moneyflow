import { NavLink } from 'react-router-dom';
import { useTexts } from '../i18n';
import { NavIcon, type NavIconName } from './icons';
import { navClass, useCurrencyQuery } from './nav';

const ITEMS: { to: string; icon: Exclude<NavIconName, 'people'> }[] = [
  { to: '/', icon: 'cycle' },
  { to: '/months', icon: 'months' },
  { to: '/transactions', icon: 'transactions' },
  { to: '/plan', icon: 'plan' },
  { to: '/categories', icon: 'categories' },
  { to: '/accounts', icon: 'accounts' },
];

export type MobileTabBarProps = { toReviewCount?: number };

export function MobileTabBar({ toReviewCount = 0 }: MobileTabBarProps) {
  const t = useTexts();
  const query = useCurrencyQuery();
  return (
    <nav aria-label={t.nav.tabs} className="tabbar">
      {ITEMS.map((i) => (
        <NavLink key={i.to} to={i.to + query} end={i.to === '/'} className={navClass}>
          <NavIcon name={i.icon} />
          {t.nav[i.icon]}
          {i.to === '/transactions' && toReviewCount > 0 ? <span className="tab-dot">{toReviewCount}</span> : null}
        </NavLink>
      ))}
    </nav>
  );
}
