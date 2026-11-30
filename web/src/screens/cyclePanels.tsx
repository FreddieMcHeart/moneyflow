import type { CycleScreen, State } from '../api';
import { approx, money, signed, type View } from '../format';
import { ComingUp } from './ComingUp';

type Props = { data: CycleScreen; view: View };

const STATE_LABEL: Record<State, string> = {
  unplanned: 'Unplanned',
  over: 'Over',
  near: 'Near limit',
  ok: 'On track',
};

export function planText(value: string, view: View): string {
  const text = money(value, view);
  return view === 'ALL' ? approx(text) : text;
}

export function CycleHeadline({ data }: Props) {
  const h = data.headline;
  const parts = [h.end ? h.start + ' – ' + h.end : h.start];
  if (h.day !== null && h.days_total !== null) parts.push('day ' + h.day + ' of ' + h.days_total);
  return (
    <header className="headline">
      <h1>{h.month}</h1>
      <p className="headline-sub">{parts.join(' · ')}</p>
    </header>
  );
}

export function StatCards({ data, view }: Props) {
  const s = data.stats;
  return (
    <div className="stat-grid">
      <section className="stat stat-income">
        <p className="eyebrow">Income</p>
        <p className="stat-value num">{money(s.income, view)}</p>
        <p className="stat-note">{s.income_count} payments</p>
      </section>
      <section className="stat stat-plan">
        <p className="eyebrow">Plan</p>
        <p className="stat-value num">{planText(s.plan, view)}</p>
        <p className="stat-note">{s.plan_categories} categories</p>
      </section>
      <section className="stat stat-spent">
        <p className="eyebrow">Spent</p>
        <p className="stat-value num">{money(s.spent, view)}</p>
        {s.spent_pct_of_plan !== null ? <p className="stat-note">{s.spent_pct_of_plan}% of plan</p> : null}
      </section>
      <section className="stat stat-left">
        <p className="eyebrow">Left</p>
        <p className="stat-value num">{money(s.left, view)}</p>
        {s.per_day_left !== null ? (
          <p className="stat-note">
            <span className="num">{money(s.per_day_left, view)}</span> <span>per day left</span>
          </p>
        ) : null}
      </section>
    </div>
  );
}

function barPct(spent: string, plan: string): number {
  const p = Number(plan);
  if (!(p > 0)) return 0;
  return Math.max(0, Math.min(100, Math.round((Number(spent) / p) * 100)));
}

export function CategoriesPanel({ data, view }: Props) {
  return (
    <section className="panel">
      <h2>Categories</h2>
      <ul className="cat-list">
        {data.categories.map((c) => (
          <li key={c.category} className="cat-row">
            <span className="cat-name">{c.category}</span>
            <span className="cat-amounts">
              <span className="num">{money(c.spent, view)}</span> <span className="of">of</span>{' '}
              <span className="num">{planText(c.plan, view)}</span>
            </span>
            <span className="bar" aria-hidden="true">
              <span className={'bar-fill bar-' + c.state} style={{ width: barPct(c.spent, c.plan) + '%' }} />
            </span>
            <span className={'chip chip-' + c.state}>{STATE_LABEL[c.state]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const R = 15.915;
const CX = 21;

function arcPoint(turns: number): string {
  const a = turns * 2 * Math.PI;
  return (CX + R * Math.sin(a)) + ' ' + (CX - R * Math.cos(a));
}

function slicePath(startPct: number, sharePct: number): string {
  const start = arcPoint(startPct / 100);
  if (sharePct >= 100) {
    return 'M ' + start + ' A ' + R + ' ' + R + ' 0 1 1 ' + arcPoint(0.5) + ' A ' + R + ' ' + R + ' 0 1 1 ' + start;
  }
  const large = sharePct > 50 ? 1 : 0;
  return 'M ' + start + ' A ' + R + ' ' + R + ' 0 ' + large + ' 1 ' + arcPoint((startPct + sharePct) / 100);
}

export function DonutPanel({ data }: Props) {
  const starts = data.pie.map((_, i) => data.pie.slice(0, i).reduce((sum, s) => sum + s.share_pct, 0));
  return (
    <section className="panel">
      <h2>Spending share</h2>
      <div className="donut-wrap">
        <svg className="donut" viewBox="0 0 42 42" role="img" aria-label="Spending share donut chart">
          <circle className="donut-track" cx="21" cy="21" r={R} fill="none" />
          {data.pie.map((slice, i) =>
            slice.share_pct > 0 ? (
              <path
                key={slice.label}
                className={'donut-slice donut-c' + ((i % 6) + 1)}
                d={slicePath(starts[i] ?? 0, slice.share_pct)}
                fill="none"
              />
            ) : null,
          )}
        </svg>
        <ul className="legend">
          {data.pie.map((slice, i) => (
            <li key={slice.label} className="legend-row">
              <span className={'swatch donut-c' + ((i % 6) + 1)} aria-hidden="true" />
              <span>{slice.label}</span>
              <span className="num">{slice.share_pct}%</span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function ComingUpPanel({ data, view }: Props) {
  return (
    <section className="panel">
      <h2>Coming up</h2>
      <ComingUp items={data.coming_up} view={view} />
    </section>
  );
}

export function ToReviewPanel({ data, view }: Props) {
  return (
    <section className="panel">
      <h2>To review</h2>
      <ul className="review-list">
        {data.to_review.map((t) => (
          <li key={t.transaction_id + ':' + t.part} className="review-row">
            <span className="review-desc">{t.description}</span>
            <span className="num">{signed(view === 'ALL' && t.amount_uah != null ? t.amount_uah : t.amount, view)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
