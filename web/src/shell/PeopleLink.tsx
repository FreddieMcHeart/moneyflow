import { NavLink } from 'react-router-dom';
import { NavIcon } from './icons';
import { useCurrencyQuery } from './nav';

// The phone has no sidebar: People is a button in the topbar.
export function PeopleLink({ waiting }: { waiting: number }) {
  const query = useCurrencyQuery();
  return (
    <NavLink to={'/people' + query} className={({ isActive }) => (isActive ? 'topbar-people active' : 'topbar-people')}>
      <NavIcon name="people" />
      <span className="vh">People</span>
      {waiting > 0 ? (
        <>
          <span className="topbar-people-count">{waiting}</span>
          <span className="vh"> waiting</span>
        </>
      ) : null}
    </NavLink>
  );
}
