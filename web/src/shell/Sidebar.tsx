import { NavLink } from 'react-router-dom';
import { navClass } from './nav';

const ITEMS = [
  { name: 'This cycle', to: '/' },
  { name: 'Months', to: '/months' },
  { name: 'Transactions', to: '/transactions' },
  { name: 'Plan', to: '/plan' },
  { name: 'Categories', to: '/categories' },
];

export function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">MoneyFlow</div>
      <nav aria-label="Main" className="nav-list">
        {ITEMS.map((i) => (
          <NavLink key={i.to} to={i.to} end={i.to === '/'} className={navClass}>
            {i.name}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
