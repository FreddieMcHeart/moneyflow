import type { ComingUp as ComingUpItem } from '../api';
import { approx, money, type View } from '../format';

export type ComingUpProps = {
  items: ComingUpItem[];
  view: View;
};

export function ComingUp({ items, view }: ComingUpProps) {
  return (
    <ul className="coming-list">
      {items.map((item, i) => {
        const plan = money(item.plan, view);
        return (
          <li key={i} className="row coming-row">
            <span className="coming-name">{item.subcategory ?? item.category}</span>
            <span className="num">{view === 'ALL' ? approx(plan) : plan}</span>
          </li>
        );
      })}
    </ul>
  );
}
