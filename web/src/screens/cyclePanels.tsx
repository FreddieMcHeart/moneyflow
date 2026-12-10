import type { CSSProperties, ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { CategoryLine, CycleScreen, State, SubLine } from '../api';
import { approx, money, signed, type View } from '../format';
import { CardIcon, type CardIconName } from '../shell/icons';
import { CAT_NONE, useCategoryColour } from '../categoryColour';
import { useTheme } from '../theme';
import { ComingUp } from './ComingUp';

type Props = { data: CycleScreen; view: View };

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

// ISO date "YYYY-MM-DD" -> "10 Nov", read from the string so no timezone applies.
function dayMonth(iso: string): string {
  const [, m = '1', d = '1'] = iso.split('-');
  return Number(d) + ' ' + (MONTHS[Number(m) - 1] ?? '');
}

// "YYYY-MM" (headline.month) -> "November"
function monthName(iso: string): string {
  const [, m = '1'] = iso.split('-');
  return MONTH_NAMES[Number(m) - 1] ?? iso;
}

export function planText(value: string, view: View): string {
  const text = money(value, view);
  return view === 'ALL' ? approx(text) : text;
}

type HeadlineProps = Props & { aside?: ReactNode };

export function CycleHeadline({ data, aside }: HeadlineProps) {
  const h = data.headline;
  const parts = [h.end ? dayMonth(h.start) + ' – ' + dayMonth(h.end) : 'from ' + dayMonth(h.start)];
  if (h.day !== null && h.days_total !== null) parts.push('day ' + h.day + ' of ' + h.days_total);
  return (
    <header className="headline head">
      <div>
        <h1>{monthName(h.month)} cycle</h1>
        <p className="headline-sub">{parts.join(' · ')}</p>
      </div>
      {aside}
    </header>
  );
}

type StatProps = Props & { mobile?: boolean };

function StatCard(props: { cls: string; icon: CardIconName; label: string; value: string; children?: ReactNode }) {
  return (
    <section className={'scard ' + props.cls}>
      <div className="scard-top">
        <CardIcon name={props.icon} size={20} />
        <span className="scard-lab">{props.label}</span>
      </div>
      <p className="scard-big num">{props.value}</p>
      {props.children ? <p className="scard-cap">{props.children}</p> : null}
    </section>
  );
}

export function StatCards({ data, view, mobile = false }: StatProps) {
  const s = data.stats;
  const daysLeft = data.headline.days_left;
  const perDay = s.per_day_left;
  const values = [money(s.income, view), planText(s.plan, view), money(s.spent, view), money(s.left, view)];
  const chars = Math.max(...values.map((v) => [...v].length));
  return (
    <div className="stats-grid" style={{ '--chars': chars } as CSSProperties}>
      <StatCard cls="stat-income" icon="income" label="Income" value={values[0]}>
        {s.income_count + (mobile ? ' deposits' : ' deposits so far')}
      </StatCard>
      <StatCard cls="stat-plan" icon="planned" label="Planned" value={values[1]}>
        {(mobile ? '' : 'across ') + s.plan_categories + ' categories'}
      </StatCard>
      <StatCard cls="stat-spent" icon="spent" label="Spent" value={values[2]}>
        {s.spent_pct_of_plan !== null ? s.spent_pct_of_plan + '% of plan' : null}
      </StatCard>
      <StatCard cls="stat-left" icon="left" label="Left in plan" value={values[3]}>
        {daysLeft !== null ? daysLeft + ' days to go' : null}
        {!mobile && daysLeft !== null && perDay !== null ? ' · ' : null}
        {!mobile && perDay !== null ? (
          <>
            <span className="num">{money(perDay, view)}</span> a day
          </>
        ) : null}
      </StatCard>
    </div>
  );
}

function barPct(spent: string, plan: string): number {
  const p = Number(plan);
  if (!(p > 0)) return 0;
  return Math.max(0, Math.min(100, Math.round((Number(spent) / p) * 100)));
}

type Line = { plan: string; spent: string; left: string; state: State; count: number };

export function noSpendingYet(line: { plan: string; count: number }): boolean {
  return line.count === 0 && Number(line.plan) > 0;
}

export function chipOf(l: Line, view: View): { text: string; cls: string } {
  if (noSpendingYet(l)) return { text: 'no spending yet', cls: ' cchip-none' };
  if (l.state === 'unplanned') return { text: 'unplanned', cls: '' };
  if (l.state === 'over') return { text: 'over ' + money(l.left.replace(/^-/, ''), view), cls: ' cchip-over' };
  // A line under two units short of its plan reads as paid (MF-14): kopecks left over are not money still to pay.
  if (Number(l.plan) > 0 && Number(l.spent) > 0 && Number(l.left) >= 0 && Number(l.left) < 2) return { text: 'paid', cls: ' cchip-paid' };
  return { text: money(l.left, view) + ' left', cls: '' };
}

function Bar({ line }: { line: Line }) {
  return (
    <div className="bar" aria-hidden="true">
      <i className={line.state === 'over' ? 'o' : ''} style={{ width: barPct(line.spent, line.plan) + '%' }} />
    </div>
  );
}

function Amounts({ line, view }: { line: Line; view: View }) {
  return (
    <div className="num cat-amounts">
      <span>{money(line.spent, view)}</span> <span className="muted">/</span>{' '}
      <span className="muted">{planText(line.plan, view)}</span>
    </div>
  );
}

function SubRow({ sub, view, colour }: { sub: SubLine; view: View; colour: string }) {
  const chip = chipOf(sub, view);
  const [theme] = useTheme();
  // Dark only: the sub row carries the category colour so its stripe and bar match the card.
  const style = theme === 'dark' ? ({ '--cat': colour } as CSSProperties) : undefined;
  return (
    <li className="row cat sub" style={style}>
      <div className="cname">
        <span className="cat-dot" aria-hidden="true" style={{ '--cat': colour } as CSSProperties} />
        <span>{sub.subcategory ?? 'Other'}</span> <span className="muted small">{sub.count} tx</span>
      </div>
      <Bar line={sub} />
      <Amounts line={sub} view={view} />
      <span className={'cchip' + chip.cls}>{chip.text}</span>
    </li>
  );
}

function PanelHead(props: { icon: CardIconName; title: string; count?: number; right?: ReactNode }) {
  return (
    <div className="ph">
      <CardIcon name={props.icon} size={18} />
      <h2>{props.title}</h2>
      {props.count !== undefined ? <span className="cnt">{props.count}</span> : null}
      {props.right ? <span className="va">{props.right}</span> : null}
    </div>
  );
}

const MOBILE_CATEGORY_LIMIT = 6;

function MobileCategoryRow({ c, view, colour }: { c: CategoryLine; view: View; colour: string }) {
  const [theme] = useTheme();
  const chip = chipOf(c, view);
  return (
    <li className="row cat-stripe" style={{ '--cat': colour } as CSSProperties}>
      <div className="l1">
        <span className="cname">{c.category}</span>
        <span className={'cchip' + chip.cls}>{chip.text}</span>
      </div>
      <div className="l2 num">
        <span>{money(c.spent, view)}</span>
        <span>
          {theme === 'dark' ? <span className="muted">{' / '}</span> : <span className="muted">of</span>} <span className="muted">{planText(c.plan, view)}</span>
        </span>
      </div>
      <Bar line={c} />
    </li>
  );
}

export function CategoriesPanel({ data, view, mobile = false }: StatProps) {
  const colourOf = useCategoryColour();
  const cats = data.categories;
  const shown = mobile ? cats.slice(0, MOBILE_CATEGORY_LIMIT) : cats;
  const more = cats.length - shown.length;
  return (
    <section className="panel p-sky">
      <PanelHead icon="planned" title="Plan vs actual" count={cats.length} right={mobile ? undefined : 'By category'} />
      <ul className="row-list">
        {mobile
          ? shown.map((c) => <MobileCategoryRow key={c.category} c={c} view={view} colour={colourOf(c.category)} />)
          : shown.flatMap((c) => {
              const chip = chipOf(c, view);
              return [
                <li key={c.category} className="row cat cat-stripe" style={{ '--cat': colourOf(c.category) } as CSSProperties}>
                  <div className="cname">
                    <span>{c.category}</span> <span className="muted small">{c.count} tx</span>
                  </div>
                  <Bar line={c} />
                  <Amounts line={c} view={view} />
                  <span className={'cchip' + chip.cls}>{chip.text}</span>
                </li>,
                ...c.subcategories.map((sub, i) => <SubRow key={c.category + ':' + i} sub={sub} view={view} colour={colourOf(c.category)} />),
              ];
            })}
      </ul>
      {more > 0 ? <p className="more">{more} more categories</p> : null}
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

export function DonutPanel({ data, view }: Props) {
  const colourOf = useCategoryColour();
  const sliceColour = (label: string) => (label === 'Other' ? CAT_NONE : colourOf(label));
  const starts = data.pie.map((_, i) => data.pie.slice(0, i).reduce((sum, s) => sum + s.share_pct, 0));
  return (
    <section className="panel p-salmon">
      <PanelHead icon="pie" title="Where the money went" />
      <div className="donut-box">
        <svg className="donut" viewBox="0 0 42 42" role="img" aria-label="Spending share donut chart">
          <circle className="donut-track" cx="21" cy="21" r={R} fill="none" />
          {data.pie.map((slice, i) =>
            slice.share_pct > 0 ? (
              <path
                key={slice.label}
                className="donut-slice"
                style={{ stroke: sliceColour(slice.label) }}
                d={slicePath(starts[i] ?? 0, slice.share_pct)}
                fill="none"
              />
            ) : null,
          )}
        </svg>
        <div className="donut-hole">
          <span>
            <b className="num">{money(data.stats.spent, view)}</b>
            <span className="muted small">spent</span>
          </span>
        </div>
      </div>
      <ul className="legend">
        {data.pie.map((slice) => (
          <li key={slice.label} className="leg">
            <span className="swatch" aria-hidden="true" style={{ background: sliceColour(slice.label) }} />
            <span>{slice.label}</span>
            <span className="num">{money(slice.spent, view)}</span>
            <span className="muted pc">{slice.share_pct}%</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ComingUpPanel({ data, view }: Props) {
  return (
    <section className="panel p-plain">
      <PanelHead icon="calendar" title="Coming up" count={data.coming_up.length} />
      <ComingUp items={data.coming_up} view={view} />
    </section>
  );
}

export function ToReviewPanel({ data, view }: Props) {
  const [theme] = useTheme();
  const dark = theme === 'dark';
  return (
    <section className="panel p-butter">
      <PanelHead
        icon="alert"
        title="To review"
        count={data.to_review.length}
        right={<Link className="panel-link" to="/transactions">View all</Link>}
      />
      <ul className="row-list">
        {data.to_review.map((t) => (
          <li key={t.transaction_id + ':' + t.part} className="row review-row">
            <span className="muted small">{dayMonth(t.date)}</span>
            <div className="tname">
              <span className="review-desc">{t.description}</span>
              {dark ? (
                <span className="mcc-chip">{t.mcc !== null ? 'MCC ' + t.mcc : 'MCC none'}</span>
              ) : t.mcc !== null ? (
                <div className="muted small">MCC {t.mcc}</div>
              ) : null}
            </div>
            <span className="num">{signed(view === 'ALL' && t.amount_uah != null ? t.amount_uah : t.amount, view)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
