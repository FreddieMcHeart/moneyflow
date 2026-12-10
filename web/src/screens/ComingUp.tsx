import type { CSSProperties } from 'react';
import type { ComingUp as ComingUpItem } from '../api';
import { useCategoryColour } from '../categoryColour';
import { approx, money, type View } from '../format';

export type ComingUpProps = {
  items: ComingUpItem[];
  view: View;
};

export function ComingUp({ items, view }: ComingUpProps) {
  const colourOf = useCategoryColour();
  return (
    <ul className="coming-list">
      {items.map((item, i) => {
        const plan = money(item.plan, view);
        return (
          <li key={i} className="row coming-row">
            <span className="coming-name">
              <span className="cat-dot" aria-hidden="true" style={{ '--cat': colourOf(item.category) } as CSSProperties} />
              {item.subcategory ?? item.category}
            </span>
            <span className="num">{view === 'ALL' ? approx(plan) : plan}</span>
          </li>
        );
      })}
    </ul>
  );
}
