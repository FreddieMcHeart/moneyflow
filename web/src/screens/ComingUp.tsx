import { useLayoutEffect, useRef, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { CycleScreen } from '../api';
import { useCategoryColour } from '../categoryColour';
import { dayMonth, planText, type View } from '../format';
import { EmptyState } from '../components/EmptyState';
import { CardIcon } from '../shell/icons';
import { CheckCircleIcon } from '../components/Icons';
import { useCloseLine } from './closeLine';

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
  // a closed cycle always has a length, one that has not started has none
  const text = !data.headline.open
    ? data.headline.days_total === null
      ? 'This cycle has not started yet.'
      : 'This cycle is closed.'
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

// A row that leaves while it holds the focus hands it to the panel, not to the next tick.
// The cleanup runs while the row is still in the page, so it can tell.
function Row({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLLIElement>(null);
  useLayoutEffect(() => {
    const row = ref.current;
    return () => {
      if (row?.contains(document.activeElement)) row.closest('section')?.focus();
    };
  }, []);
  return (
    <li ref={ref} className="row coming-row">
      {children}
    </li>
  );
}

export function ComingUp({ data, view }: ComingUpProps) {
  const items = data.coming_up;
  const colourOf = useCategoryColour();
  const close = useCloseLine();
  if (items.length === 0) return <EmptyComingUp data={data} view={view} />;
  return (
    <>
      <ul className="coming-list">
        {items.map((item) => {
          const chip = chipOfDays(item.days);
          return (
            // keyed by line: a button must never turn into the button of the next line under the focus
            <Row key={item.category + '/' + (item.subcategory ?? '')}>
              <span className="muted small coming-date">{dayMonth(item.due)}</span>
              <span className="coming-main">
                <span className="coming-name">
                  <span className="cat-dot" aria-hidden="true" style={colourOf(item.category)} />
                  <span>{item.subcategory ?? item.category}</span>
                </span>
                <span className={'chip' + chip.cls}>{chip.text}</span>
              </span>
              <span className="num">{planText(item.left, view)}</span>
              {close && data.headline.open ? (
                <button
                  type="button"
                  className="btn btn-icon tick"
                  aria-label={'Close ' + (item.subcategory ?? item.category)}
                  onClick={(e) => {
                    const body = { month: data.headline.month, category: item.category, subcategory: item.subcategory ?? '', closed: true };
                    void close.send({ body, place: 'coming', announce: true }, e.currentTarget);
                  }}
                >
                  <CheckCircleIcon size={16} />
                </button>
              ) : null}
            </Row>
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
