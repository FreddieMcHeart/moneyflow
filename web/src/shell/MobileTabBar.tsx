import { NavLink } from 'react-router-dom';
import { navClass } from './nav';

const ITEMS = [
  { name: 'Cycle', to: '/' },
  { name: 'Months', to: '/months' },
  { name: 'Money', to: '/transactions' },
  { name: 'Plan', to: '/plan' },
  { name: 'Categories', to: '/categories' },
];

export function MobileTabBar() {
  return (
    <nav aria-label="Tabs" className="tabbar">
      {ITEMS.map((i) => (
        <NavLink key={i.to} to={i.to} end={i.to === '/'} className={navClass}>
          {i.name}
        </NavLink>
      ))}
    </nav>
  );
}
