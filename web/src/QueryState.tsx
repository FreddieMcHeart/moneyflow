import type { ReactNode } from 'react';
import { EmptyState } from './components/EmptyState';
import { CheckCircleIcon } from './components/Icons';

export type QueryStateProps<T> = {
  isPending: boolean;
  isError: boolean;
  error: Error | null;
  data: T | undefined;
  refetch: () => unknown;
  isEmpty: (data: T) => boolean;
  children: (data: T) => ReactNode;
};

export function QueryState<T>({
  isPending,
  isError,
  error,
  data,
  refetch,
  isEmpty,
  children,
}: QueryStateProps<T>): ReactNode {
  if (isPending) return <div role="status">Loading…</div>;
  // A failed reload keeps what is on screen, so an open form and its typed text survive.
  if (isError && data === undefined) {
    return (
      <div>
        <p>{error?.message ?? 'Something went wrong'}</p>
        <button type="button" className="btn btn-secondary" onClick={() => void refetch()}>
          Retry
        </button>
      </div>
    );
  }
  if (data === undefined || isEmpty(data)) return <EmptyState icon={<CheckCircleIcon />} title="Nothing here yet" />;
  return children(data);
}
