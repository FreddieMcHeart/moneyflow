import { useQuery } from '@tanstack/react-query';
import { useState, type CSSProperties, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { getMonths, type HistoryCell, type MonthsScreen as MonthsData } from '../api';
import { useCategoryColour } from '../categoryColour';
import { DataTable, type Column } from '../components/DataTable';
import { money, type View, parseView } from '../format';
import { useTexts } from '../i18n';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { planText, StatCard } from './cyclePanels';
import type { CardIconName } from '../shell/icons';

type Mode = 'spent' | 'plan' | 'count';

const MODES: Mode[] = ['spent', 'plan', 'count'];

function Averages({ data, view }: { data: MonthsData; view: View }) {
  const t = useTexts();
  const a = data.averages;
  const cards: { cls: string; icon: CardIconName; label: string; value: string }[] = [
    { cls: 'stat-income', icon: 'income', label: t.monthsPage.income, value: money(a.income, view) },
    { cls: 'stat-plan', icon: 'planned', label: t.monthsPage.plan, value: planText(a.plan, view) },
    { cls: 'stat-spent', icon: 'spent', label: t.monthsPage.spent, value: money(a.spent, view) },
    { cls: 'stat-left', icon: 'left', label: t.monthsPage.balance, value: money(a.balance, view) },
  ];
  const chars = Math.max(...cards.map((c) => [...c.value].length));
  return (
    <section className="stat-grid months-stats" aria-label={t.monthsPage.averages} style={{ '--chars': chars } as CSSProperties}>
      {cards.map((c) => (
        <StatCard key={c.label} cls={c.cls} icon={c.icon} label={c.label} value={c.value}>
          {t.monthsPage.cycles(a.cycles_counted)}
        </StatCard>
      ))}
    </section>
  );
}

function Overview({ data, view }: { data: MonthsData; view: View }) {
  const t = useTexts();
  const columns: Column[] = [
    { key: 'month', label: t.common.month },
    { key: 'income', label: t.monthsPage.income, align: 'right' },
    { key: 'plan', label: t.monthsPage.plan, align: 'right' },
    { key: 'spent', label: t.monthsPage.spent, align: 'right' },
    { key: 'balance', label: t.monthsPage.balance, align: 'right' },
    { key: 'days', label: t.monthsPage.daysLeftColumn, align: 'right' },
    { key: 'status', label: t.monthsPage.cycleColumn, align: 'right' },
  ];
  const openMonth = data.overview.find((m) => m.open)?.month;
  const status = (m: MonthsData['overview'][number]) => {
    if (m.open) return t.monthsPage.open;
    return openMonth !== undefined && m.month > openMonth ? t.monthsPage.notStarted : t.monthsPage.closed;
  };
  const rows = data.overview.map((m) => ({
    month: m.month,
    days:
      m.days_left !== null ? t.monthsPage.daysLeft(m.days_left, (words) => <span className="days-unit">{words}</span>) : '–',
    status: <span className={m.open ? 'chip chip-ok chip-month' : 'chip chip-month'}>{status(m)}</span>,
    income: money(m.income, view),
    plan: planText(m.plan, view),
    spent: money(m.spent, view),
    balance: money(m.balance, view),
  }));
  return (
    <section className="panel card-rows" aria-labelledby="months-overview">
      <div className="panel-head">
        <h2 id="months-overview">{t.monthsPage.overview}</h2>
        <span className="chip chip-count">{data.overview.length}</span>
      </div>
      <DataTable columns={columns} rows={rows} label={t.monthsPage.overviewTable} />
    </section>
  );
}

function cellText(cell: HistoryCell, mode: Mode, view: View): string {
  if (mode === 'count') return String(cell.count);
  if (mode === 'plan') return planText(cell.plan, view);
  return money(cell.spent, view);
}

function History({ data, view }: { data: MonthsData; view: View }) {
  const t = useTexts();
  const [mode, setMode] = useState<Mode>('spent');
  const colourOf = useCategoryColour();
  const { months, rows } = data.history;
  const columns: Column[] = [
    { key: 'category', label: t.txFields.category },
    ...months.map((m) => ({ key: m, label: m, align: 'right' as const })),
  ];
  const tableRows = rows.map((r) => {
    const row: Record<string, ReactNode> = {
      category: (
        <>
          <span className="cat-dot" aria-hidden="true" style={colourOf(r.category)} />
          {r.category}
        </>
      ),
    };
    for (const m of months) {
      const cell = r.cells.find((c) => c.month === m);
      row[m] = cell ? cellText(cell, mode, view) : <span className="dash">—</span>;
    }
    return row;
  });
  return (
    <section className="panel panel-cream card-rows" aria-labelledby="months-history">
      <div className="panel-head">
        <h2 id="months-history">{t.monthsPage.history}</h2>
        <span className="chip chip-count">{rows.length}</span>
        <div className="segmented panel-head-end" role="group" aria-label={t.monthsPage.historyValue}>
          {MODES.map((o) => (
            <button key={o} type="button" aria-pressed={mode === o} onClick={() => setMode(o)}>
              {t.monthsPage[o]}
            </button>
          ))}
        </div>
      </div>
      <DataTable columns={columns} rows={tableRows} label={t.monthsPage.historyTable} />
    </section>
  );
}

export function MonthsScreen() {
  const t = useTexts();
  const [params] = useSearchParams();
  const view = parseView(params.get('currency'));
  const query = useQuery({
    queryKey: ['months', view],
    queryFn: () => getMonths(view),
  });
  const ov = query.data?.overview ?? [];
  return (
    <>
      <header className="headline page-head">
        <div>
          <h1>{t.nav.months}</h1>
          {ov.length > 0 ? (
            <p className="headline-sub">
              {t.monthsPage.range(ov.length, ov[ov.length - 1]?.month ?? '', ov[0]?.month ?? '')}
            </p>
          ) : null}
        </div>
        <CurrencyToggle />
      </header>
      <QueryState
        isPending={query.isPending}
        isError={query.isError}
        error={query.error}
        data={query.data}
        refetch={query.refetch}
        isEmpty={(d) => d.overview.length === 0 && d.history.rows.length === 0}
      >
        {(d) => (
          <div className="cycle">
            <Averages data={d} view={view} />
            <Overview data={d} view={view} />
            <History data={d} view={view} />
          </div>
        )}
      </QueryState>
    </>
  );
}
