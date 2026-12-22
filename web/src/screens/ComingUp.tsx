import { Link } from 'react-router-dom';
import type { CycleScreen } from '../api';
import { useCategoryColour } from '../categoryColour';
import { dayMonth, planText, type View } from '../format';
import { EmptyState } from '../components/EmptyState';
import { CardIcon } from '../shell/icons';

export type ComingUpProps = {
  data: CycleScreen;
  view: View;
};

function chipOfDays(days: number): { text: string; cls: string } {
  if (days === 0) return { text: 'today', cls: ' chip-ok' };
  const count = Math.abs(days);
  const unit = count === 1 ? ' day' : ' days';
  return days < 0 ? { text: count + unit + ' late', cls: ' chip-over' } : { text: 'in ' + count + unit, cls: '' };
}

// First match wins.
function EmptyComingUp({ data, view }: ComingUpProps) {
  const noDays = data.headline.open && !data.due_set;
  const text = !data.headline.open
    ? 'This cycle is closed.'
    : noDays
      ? 'No payment has a due day yet.'
      : view !== 'ALL'
        ? 'Nothing to pay in this currency.'
        : 'Every payment with a due day is made or closed.';
  return (
    <div className="coming-empty">
      <EmptyState icon={<CardIcon name="calendar" size={20} />} title={text} />
      {noDays ? (
        <Link className="btn btn-ghost" to="/plan">
          Set due days on Plan
        </Link>
      ) : null}
    </div>
  );
}

export function ComingUp({ data, view }: ComingUpProps) {
  const items = data.coming_up;
  const colourOf = useCategoryColour();
  if (items.length === 0) return <EmptyComingUp data={data} view={view} />;
  return (
    <>
      <ul className="coming-list">
        {items.map((item, i) => {
          const chip = chipOfDays(item.days);
          return (
            <li key={i} className="row coming-row">
              <span className="muted small coming-date">{dayMonth(item.due)}</span>
              <span className="coming-main">
                <span className="coming-name">
                  <span className="cat-dot" aria-hidden="true" style={colourOf(item.category)} />
                  <span>{item.subcategory ?? item.category}</span>
                </span>
                <span className={'chip' + chip.cls}>{chip.text}</span>
              </span>
              <span className="num">{planText(item.left, view)}</span>
            </li>
          );
        })}
      </ul>
      {data.bank_to !== null && items.some((item) => item.days < 0) ? (
        <p className="muted small coming-note">
          Bank data up to {dayMonth(data.bank_to) + '.'} A payment made later is not here yet.
        </p>
      ) : null}
    </>
  );
}
