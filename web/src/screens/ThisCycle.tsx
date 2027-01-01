import { useQuery } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError, getCycle, getMeta, type CycleScreen, type Meta } from '../api';
import { BankCard, useHeldWindow } from '../components/BankLoad';
import { EmptyPage } from '../components/EmptyPage';
import { parseView, type View } from '../format';
import { QueryState } from '../QueryState';
import { useIsPhone } from '../useIsPhone';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import { NavIcon } from '../shell/icons';
import {
  CategoriesPanel,
  ComingUpPanel,
  CycleHeadline,
  DonutPanel,
  StatCards,
  ToReviewPanel,
} from './cyclePanels';
import { CloseLineProvider } from './closeLine';
import { SalaryAnswer, SalaryCards } from './SalaryMonth';
import { ThisCycleMobile } from './ThisCycleMobile';

export type ThisCycleProps = {
  data: CycleScreen;
  view: View;
  toolbar?: ReactNode;
  cards?: ReactNode; // under the headline
};

// Desktop layout, given data.
export function ThisCycle({ data, view, toolbar, cards }: ThisCycleProps) {
  return (
    <div className="cycle" data-layout="desktop">
      <CycleHeadline data={data} view={view} aside={toolbar} />
      {cards}
      <StatCards data={data} view={view} />
      <div className="cycle-cols">
        <CategoriesPanel data={data} view={view} />
        <DonutPanel data={data} view={view} />
      </div>
      <div className="cycle-cols cycle-lists">
        <ToReviewPanel data={data} view={view} />
        <ComingUpPanel data={data} view={view} />
      </div>
    </div>
  );
}

// What to do next when no cycle is open; without meta the bank rows are the first step.
function NoCycleHint({ meta }: { meta: Meta | undefined }) {
  const icon = <NavIcon name="cycle" />;
  if (meta?.waiting_salaries?.length) {
    return <EmptyPage icon={icon} title="Give your salary a month" lines={['No month is open yet. It opens when you choose the month of the salary above.']} />;
  }
  if (meta?.months_by === 'calendar') {
    return <EmptyPage icon={icon} title="Your first month has not started" lines={['This page fills in when it does. You can load bank rows and sort them now.']} />;
  }
  return (
    <EmptyPage
      icon={icon}
      title="Load your bank rows"
      lines={['No month is open yet. The first salary on an income account opens one.', 'The README says how to load a CSV file from your bank.']}
    />
  );
}

// Data wrapper: reads ?currency=, fetches /api/cycle through react-query, renders QueryState,
// picks the mobile layout when (max-width: 639px) matches.
export function ThisCycleScreen() {
  const [params] = useSearchParams();
  const view = parseView(params.get('currency'));
  const month = params.get('month') ?? undefined;
  const mobile = useIsPhone();
  const query = useQuery({
    queryKey: ['cycle', month, view],
    queryFn: () => getCycle(month, view),
  });
  // the salary whose month is being chosen
  const [salaryId, setSalaryId] = useState<string | null>(null);
  const held = useHeldWindow();
  const cards = (
    <>
      <BankCard held={held} />
      <SalaryCards onChoose={setSalaryId} />
    </>
  );
  // No open cycle yet (404 without ?month=) is an empty state, not an error; an explicit month 404 stays an error.
  const noOpenCycle = !month && query.error instanceof ApiError && query.error.status === 404;
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta, refetchOnMount: false, retryOnMount: false });
  // one failed try is enough: the hint must not wait for the retries
  const metaKnown = meta.data !== undefined || meta.failureCount > 0 || meta.errorUpdateCount > 0;
  // the last open month can go away and leave its old answer in the cache
  const missing = noOpenCycle || (!query.data && query.error instanceof ApiError && query.error.status === 404);
  return (
    <CloseLineProvider>
      {noOpenCycle ? (
        <header className="headline page-head">
          <div>
            <h1>This cycle</h1>
          </div>
          <CurrencyToggle />
        </header>
      ) : query.data ? null : (
        <div className="cycle-toolbar">
          <CurrencyToggle />
        </div>
      )}
      {/* no cycle to show (none open, or no such month): the cards still ask */}
      {missing ? (
        <div className={noOpenCycle ? 'cycle' : undefined}>
          {cards}
          {noOpenCycle && metaKnown ? <NoCycleHint meta={meta.data} /> : null}
        </div>
      ) : null}
      {noOpenCycle && metaKnown ? null : (
        <QueryState
          isPending={query.isPending || noOpenCycle}
          isError={query.isError}
          error={query.error}
          data={query.data}
          refetch={query.refetch}
          // a cycle with no rows still has a title and stats; each panel shows its own empty state
          isEmpty={() => false}
        >
          {(d) =>
            mobile ? (
              <ThisCycleMobile data={d} view={view} toolbar={<CurrencyToggle />} cards={cards} />
            ) : (
              <ThisCycle data={d} view={view} toolbar={<CurrencyToggle />} cards={cards} />
            )
          }
        </QueryState>
      )}
      {held.window}
      <SalaryAnswer id={salaryId} onClose={() => setSalaryId(null)} />
    </CloseLineProvider>
  );
}
