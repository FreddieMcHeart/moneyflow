import { useQuery } from '@tanstack/react-query';
import { useSyncExternalStore } from 'react';
import { useSearchParams } from 'react-router-dom';
import { getCycle, type CycleScreen } from '../api';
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
};

// Desktop layout, given data.
export function ThisCycle({ data, view }: ThisCycleProps) {
  return (
    <div className="cycle" data-layout="desktop">
      <CycleHeadline data={data} view={view} />
      <StatCards data={data} view={view} />
      <div className="cycle-cols">
        <CategoriesPanel data={data} view={view} />
        <DonutPanel data={data} view={view} />
      </div>
      <div className="cycle-cols">
        <ComingUpPanel data={data} view={view} />
        <ToReviewPanel data={data} view={view} />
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
  return raw === 'USD' || raw === 'ALL' ? raw : 'UAH';
}

// Data wrapper: reads ?currency=, fetches /api/cycle through react-query, renders QueryState,
// picks the mobile layout when (max-width: 639px) matches.
export function ThisCycleScreen() {
  const [params] = useSearchParams();
  const view = parseView(params.get('currency'));
  const month = params.get('month') ?? undefined;
  const mobile = useSyncExternalStore(subscribe, isMobile, () => false);
  const query = useQuery({
    queryKey: ['cycle', month, view],
    queryFn: () => getCycle(month, view),
  });
  return (
    <>
      <div className="cycle-toolbar">
        <CurrencyToggle />
      </div>
      <QueryState
        isPending={query.isPending}
        isError={query.isError}
        error={query.error}
        data={query.data}
        refetch={query.refetch}
        isEmpty={(d) =>
          d.categories.length === 0 && d.pie.length === 0 && d.coming_up.length === 0 && d.to_review.length === 0
        }
      >
        {(d) => (mobile ? <ThisCycleMobile data={d} view={view} /> : <ThisCycle data={d} view={view} />)}
      </QueryState>
    </>
  );
}
