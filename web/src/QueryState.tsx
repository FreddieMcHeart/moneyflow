import type { ReactNode } from 'react';
import { loadFailed } from './api';
import { EmptyState } from './components/EmptyState';
import { CheckCircleIcon } from './components/Icons';
import { useTexts } from './i18n';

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
  const t = useTexts();
  if (isPending) return <div role="status">{t.queryState.loading}</div>;
  if (loadFailed({ isError, error, data })) {
    return (
      <div>
        <p>{error?.message ?? t.queryState.failed}</p>
        <button type="button" className="btn btn-secondary" onClick={() => void refetch()}>
          {t.queryState.retry}
        </button>
      </div>
    );
  }
  if (data === undefined || isEmpty(data)) return <EmptyState icon={<CheckCircleIcon />} title={t.queryState.empty} />;
  return children(data);
}
