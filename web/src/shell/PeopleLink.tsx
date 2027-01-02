import { NavLink } from 'react-router-dom';
import { useTexts } from '../i18n';
import { NavIcon } from './icons';
import { useCurrencyQuery } from './nav';

// The phone has no sidebar: People is a button in the topbar.
export function PeopleLink({ waiting }: { waiting: number }) {
  const t = useTexts();
  const query = useCurrencyQuery();
  return (
    <NavLink to={'/people' + query} className={({ isActive }) => (isActive ? 'topbar-people active' : 'topbar-people')}>
      <NavIcon name="people" />
      <span className="vh">{t.nav.people}</span>
      {waiting > 0
        ? t.nav.waitingBadge(
            waiting,
            (count) => <span className="topbar-people-count">{count}</span>,
            (words) => <span className="vh">{words}</span>,
          )
        : null}
    </NavLink>
  );
}
