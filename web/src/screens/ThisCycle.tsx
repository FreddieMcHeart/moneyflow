import { useQuery } from '@tanstack/react-query';
import { useSyncExternalStore, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError, getCycle, type CycleScreen } from '../api';
import type { View } from '../format';
import { QueryState } from '../QueryState';
import { CurrencyToggle } from '../shell/CurrencyToggle';
import {
  CategoriesPanel,
  ComingUpPanel,
  CycleHeadline,
  DonutPanel,
  StatCards,
  ToReviewPanel,
} from './cyclePanels';
import { ThisCycleMobile } from './ThisCycleMobile';

export type ThisCycleProps = {
  data: CycleScreen;
  view: View;
  toolbar?: ReactNode;
};

// Desktop layout, given data.
export function ThisCycle({ data, view, toolbar }: ThisCycleProps) {
  return (
    <div className="cycle" data-layout="desktop">
      <CycleHeadline data={data} view={view} aside={toolbar} />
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

const MOBILE_QUERY = '(max-width: 639px)';

function subscribe(onChange: () => void): () => void {
  if (typeof window.matchMedia !== 'function') return () => undefined;
  const mq = window.matchMedia(MOBILE_QUERY);
  mq.addEventListener('change', onChange);
  return () => mq.removeEventListener('change', onChange);
}

function isMobile(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(MOBILE_QUERY).matches;
}

function parseView(raw: string | null): View {
  return raw === 'UAH' || raw === 'USD' ? raw : 'ALL';
}

// Data wrapper: reads ?currency=, fetches /api/cycle through react-query, renders QueryState,
// picks the mobile layout when (max-width: 639px) matches.
function isEmptyCycle(d: CycleScreen): boolean {
  return d.categories.length === 0 && d.pie.length === 0 && d.coming_up.length === 0 && d.to_review.length === 0;
}

export function ThisCycleScreen() {
  const [params] = useSearchParams();
  const view = parseView(params.get('currency'));
  const month = params.get('month') ?? undefined;
  const mobile = useSyncExternalStore(subscribe, isMobile, () => false);
  const query = useQuery({
    queryKey: ['cycle', month, view],
    queryFn: () => getCycle(month, view),
  });
  // No open cycle yet (404 without ?month=) is an empty state, not an error; an explicit month 404 stays an error.
  const noOpenCycle = !month && query.error instanceof ApiError && query.error.status === 404;
  return (
    <>
      {query.data && !isEmptyCycle(query.data) ? null : (
        <div className="cycle-toolbar">
          <CurrencyToggle />
        </div>
      )}
      <QueryState
        isPending={query.isPending}
        isError={query.isError && !noOpenCycle}
        error={query.error}
        data={query.data}
        refetch={query.refetch}
        isEmpty={isEmptyCycle}
      >
        {(d) =>
          mobile ? (
            <ThisCycleMobile data={d} view={view} toolbar={<CurrencyToggle />} />
          ) : (
            <ThisCycle data={d} view={view} toolbar={<CurrencyToggle />} />
          )
        }
      </QueryState>
    </>
  );
}
