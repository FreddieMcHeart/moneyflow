import { useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { CategoryLine, CycleScreen, State, SubLine } from '../api';
import { dayMonth, money, planText, signed, type View } from '../format';
import { CheckCircleIcon, ChevronDown, ChevronRight } from '../components/Icons';
import { CardIcon, type CardIconName } from '../shell/icons';
import { useCategoryColour } from '../categoryColour';
import { catVars } from '../palette';
import { lineKind, useCloseLine } from './closeLine';
import { ComingUp } from './ComingUp';
import { EmptyState } from '../components/EmptyState';

type Props = { data: CycleScreen; view: View };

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

// "YYYY-MM" (headline.month) -> "November"
function monthName(iso: string): string {
  const [, m = '1'] = iso.split('-');
  return MONTH_NAMES[Number(m) - 1] ?? iso;
}

export { planText };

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

export function StatCard(props: { cls: string; icon: CardIconName; label: string; value: string; children?: ReactNode }) {
  return (
    <section className={'stat-card ' + props.cls}>
      <div className="scard-top">
        <span className="scard-lab">{props.label}</span>
        <CardIcon name={props.icon} size={20} />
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
        {s.income_count + (s.income_count === 1 ? ' deposit' : ' deposits') + (mobile ? '' : ' so far')}
      </StatCard>
      <StatCard cls="stat-plan" icon="planned" label="Planned" value={values[1]}>
        {(mobile ? '' : 'across ') + s.plan_categories + ' categories'}
      </StatCard>
      <StatCard cls="stat-spent" icon="spent" label="Spent" value={values[2]}>
        {s.spent_pct_of_plan !== null ? s.spent_pct_of_plan + '% of plan' : <>&nbsp;</>}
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

type Line = { plan: string; spent: string; left: string; state: State; count: number; closed?: boolean };

export function noSpendingYet(line: { plan: string; count: number }): boolean {
  return line.count === 0 && Number(line.plan) > 0;
}

export function chipOf(l: Line, view: View): { text: string; cls: string } {
  const kind = lineKind(l);
  if (kind === 'closed') return { text: 'closed', cls: ' chip-cat-closed' };
  if (noSpendingYet(l)) return { text: 'no spending yet', cls: ' chip-none' };
  if (kind === 'unplanned') return { text: 'unplanned', cls: ' chip-none' };
  if (kind === 'over') return { text: 'over ' + money(l.left.replace(/^-/, ''), view), cls: ' chip-cat-over' };
  if (kind === 'paid') return { text: 'paid', cls: ' chip-cat-paid' };
  return { text: money(l.left, view) + ' left', cls: '' };
}

function Bar({ line }: { line: Line }) {
  return (
    <div className="bar" aria-hidden="true">
      {line.state === 'over' ? (
        <i className="o" style={{ width: '100%', '--keep': (Number(line.spent) > 0 ? (Number(line.plan) / Number(line.spent)) * 100 : 0) + '%' } as CSSProperties} />
      ) : (
        <i style={{ width: barPct(line.spent, line.plan) + '%' }} />
      )}
    </div>
  );
}

function Amounts({ line, view }: { line: Line; view: View }) {
  return (
    <div className="num cat-amounts">
      <span className={line.closed ? 'muted' : undefined}>{money(line.spent, view)}</span> <span className="muted">/</span>{' '}
      <span className="muted">{planText(line.plan, view)}</span>
    </div>
  );
}

type SubProps = { data: CycleScreen; category: string; sub: SubLine; view: View; colour: CSSProperties };

// Close on an open planned line, Undo on a closed one. One button for both, so keyboard focus stays on it.
function LineButton({ data, category, sub }: Pick<SubProps, 'data' | 'category' | 'sub'>) {
  const close = useCloseLine();
  const open = lineKind(sub) === 'open' && Number(sub.plan) > 0;
  if (!close || !data.headline.open || !(sub.closed || open)) return null;
  const text = sub.closed ? 'Undo' : 'Close';
  const body = { month: data.headline.month, category, subcategory: sub.subcategory ?? '', closed: !sub.closed };
  return (
    <button
      type="button"
      className={'btn btn-secondary line-btn' + (sub.closed ? '' : ' line-close')}
      aria-label={text + ' ' + (sub.subcategory ?? 'Other')}
      onClick={() => void close.send({ body, announce: true })}
    >
      {text}
    </button>
  );
}

function SubRow({ data, category, sub, view, colour }: SubProps) {
  const chip = chipOf(sub, view);
  return (
    <li className="row cat sub" style={colour}>
      <div className="cname">
        <span className="cat-dot" aria-hidden="true" style={colour} />
        <span className="line-text">
          <span className="line-name">{sub.subcategory ?? 'Other'}</span> <span className="muted small">{sub.count} tx</span>
          <LineButton data={data} category={category} sub={sub} />
        </span>
      </div>
      <Bar line={sub} />
      <Amounts line={sub} view={view} />
      <span className={'chip chip-cat' + chip.cls}>{chip.text}</span>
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

function MobileAmounts({ line, view }: { line: Line; view: View }) {
  return (
    <div className="l2 num">
      <span className={line.closed ? 'muted' : undefined}>{money(line.spent, view)}</span>
      <span>
        <span className="muted">{' / '}</span> <span className="muted">{planText(line.plan, view)}</span>
      </span>
    </div>
  );
}

function MobileSubRow({ data, category, sub, view, colour }: SubProps) {
  const chip = chipOf(sub, view);
  return (
    <li className="row phone-sub" style={colour}>
      <div className="cname">
        <span className="cat-dot" aria-hidden="true" style={colour} />
        <span className="line-name">{sub.subcategory ?? 'Other'}</span>
      </div>
      <MobileAmounts line={sub} view={view} />
      <span className={'chip chip-cat' + chip.cls}>{chip.text}</span>
      <Bar line={sub} />
      <LineButton data={data} category={category} sub={sub} />
    </li>
  );
}

function MobileCategoryRow({ data, c, view, colour }: { data: CycleScreen; c: CategoryLine; view: View; colour: CSSProperties }) {
  const [open, setOpen] = useState(false);
  const chip = chipOf(c, view);
  const hasLines = c.subcategories.length > 0;
  return (
    <>
      <li className="row cat-stripe" style={colour}>
        <div className="l1">
          <span className="cname">
            {hasLines ? (
              <button type="button" className="row-open" aria-expanded={open} onClick={() => setOpen(!open)}>
                {c.category}
              </button>
            ) : (
              c.category
            )}
          </span>
          <span className={'chip chip-cat' + chip.cls}>{chip.text}</span>
        </div>
        <MobileAmounts line={c} view={view} />
        <Bar line={c} />
      </li>
      {open
        ? c.subcategories.map((sub, i) => (
            <MobileSubRow key={sub.subcategory ?? 'none-' + i} data={data} category={c.category} sub={sub} view={view} colour={colour} />
          ))
        : null}
    </>
  );
}

function CategoryGroup({ data, c, view, colour }: { data: CycleScreen; c: CategoryLine; view: View; colour: CSSProperties }) {
  const [open, setOpen] = useState(false);
  const chip = chipOf(c, view);
  return (
    <li className="cat-group" style={colour}>
      <div className="row cat">
        <div className="cname">
          {c.subcategories.length > 0 ? (
            <button type="button" className="row-open" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? <ChevronDown /> : <ChevronRight />} {c.category}
            </button>
          ) : (
            <span>{c.category}</span>
          )}{' '}
          <span className="muted small">{c.count} tx</span>
        </div>
        <Bar line={c} />
        <Amounts line={c} view={view} />
        <span className={'chip chip-cat' + chip.cls}>{chip.text}</span>
      </div>
      {open ? (
        <ul>
          {c.subcategories.map((sub, i) => (
            <SubRow key={c.category + ':' + i} data={data} category={c.category} sub={sub} view={view} colour={colour} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function CategoriesPanel({ data, view, mobile = false }: StatProps) {
  const colourOf = useCategoryColour();
  const cats = data.categories;
  const [showAll, setShowAll] = useState(false);
  const shown = mobile && !showAll ? cats.slice(0, MOBILE_CATEGORY_LIMIT) : cats;
  const more = cats.length - shown.length;
  return (
    <section className="panel p-sky">
      <PanelHead icon="planned" title="Plan vs actual" count={cats.length} right={mobile ? undefined : 'By category'} />
      {cats.length === 0 ? <EmptyState icon={<CardIcon name="planned" size={20} />} title="No categories yet" /> : null}
      <ul className="row-list">
        {mobile
          ? shown.map((c) => <MobileCategoryRow key={c.category} data={data} c={c} view={view} colour={colourOf(c.category)} />)
          : shown.map((c) => <CategoryGroup key={c.category} data={data} c={c} view={view} colour={colourOf(c.category)} />)}
      </ul>
      {more > 0 ? (
        <button type="button" className="more more-btn" onClick={() => setShowAll(true)}>
          Show {more} more categories
        </button>
      ) : null}
    </section>
  );
}

const R = 61.75;
const CX = 80;

function arcPoint(turns: number): string {
  const a = turns * 2 * Math.PI;
  return (CX + R * Math.sin(a)) + ' ' + (CX - R * Math.cos(a));
}

function slicePath(startPct: number, sharePct: number, gap: number): string {
  if (sharePct >= 100) {
    const s = arcPoint(startPct / 100);
    return 'M ' + s + ' A ' + R + ' ' + R + ' 0 1 1 ' + arcPoint(0.5) + ' A ' + R + ' ' + R + ' 0 1 1 ' + s;
  }
  let a0 = (startPct / 100) * 360;
  let a1 = ((startPct + sharePct) / 100) * 360;
  if (gap > 0) {
    const t = Math.min(gap / 2, (a1 - a0) / 4);
    a0 += t;
    a1 -= t;
  }
  const large = a1 - a0 > 180 ? 1 : 0;
  return 'M ' + arcPoint(a0 / 360) + ' A ' + R + ' ' + R + ' 0 ' + large + ' 1 ' + arcPoint(a1 / 360);
}

export function DonutPanel({ data, view }: Props) {
  const colourOf = useCategoryColour();
  const sliceVars = (label: string): CSSProperties => (label === 'Other' ? catVars(undefined) : colourOf(label));
  const parsedGap = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--donut-gap'));
  const gap = data.pie.filter((s) => s.share_pct > 0).length >= 2 && Number.isFinite(parsedGap) ? parsedGap : 0;
  const starts = data.pie.map((_, i) => data.pie.slice(0, i).reduce((sum, s) => sum + s.share_pct, 0));
  return (
    <section className="panel p-salmon">
      <PanelHead icon="pie" title="Where the money went" />
      {data.pie.length === 0 ? (
        <EmptyState icon={<CardIcon name="pie" size={20} />} title="Nothing spent yet" />
      ) : (
        <>
          <div className="donut-box">
            <svg className="donut" viewBox="0 0 160 160" role="img" aria-label="Spending share donut chart">
              <circle className="donut-track" cx={CX} cy={CX} r={R} fill="none" />
              {data.pie.map((slice, i) =>
                slice.share_pct > 0 ? (
                  <path
                    key={slice.label}
                    className="donut-slice"
                    style={sliceVars(slice.label)}
                    d={slicePath(starts[i] ?? 0, slice.share_pct, gap)}
                    fill="none"
                  />
                ) : null,
              )}
            </svg>
            <div className="donut-hole">
              <span>
                <b
                  className="num donut-total"
                  role="img"
                  title={money(data.stats.spent, view)}
                  aria-label={money(data.stats.spent, view)}
                >
                  {money(data.stats.spent, view, { whole: true })}
                </b>
                <span className="muted small">spent</span>
              </span>
            </div>
          </div>
          <ul className="legend">
            {data.pie.map((slice) => (
              <li key={slice.label} className="leg">
                <span className="swatch" aria-hidden="true" style={sliceVars(slice.label)} />
                <span>{slice.label}</span>
                <span className="num">{money(slice.spent, view)}</span>
                <span className="muted pc">{slice.share_pct}%</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export function ComingUpPanel({ data, view }: Props) {
  // tabIndex -1: focus lands on the panel when a closed row leaves
  return (
    <section className="panel p-plain" tabIndex={-1}>
      <PanelHead
        icon="calendar"
        title="Coming up"
        count={data.coming_up.length || undefined}
        right={data.coming_up.length ? planText(data.due_left, view) + ' to pay' : undefined}
      />
      <ComingUp data={data} view={view} />
    </section>
  );
}

export function ToReviewPanel({ data, view }: Props) {
  return (
    <section className="panel p-butter">
      <PanelHead
        icon="alert"
        title="To review"
        count={data.to_review.length}
        right={<Link className="panel-link" to="/transactions">View all</Link>}
      />
      {data.to_review.length === 0 ? (
        <EmptyState icon={<CheckCircleIcon />} title="Nothing to review" line="Every transaction this cycle has a category." />
      ) : (
        <ul className="row-list">
          {data.to_review.map((t) => (
            <li key={t.transaction_id + ':' + t.part} className="row review-row">
              <span className="muted small">{dayMonth(t.date)}</span>
              <div className="tname">
                <span className="review-desc">{t.description}</span>
                <span className="chip chip-mcc">{t.mcc !== null ? 'MCC ' + t.mcc : 'MCC none'}</span>
              </div>
              <span className="num">{signed(view === 'ALL' && t.amount_uah != null ? t.amount_uah : t.amount, view)}</span>
            </li>
          ))}
        </ul>
  
      )}
    </section>
  );
}
