import type { ReactNode } from 'react';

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
  if (isError) {
    return (
      <div>
        <p>{error?.message ?? 'Something went wrong'}</p>
        <button type="button" className="btn btn-secondary" onClick={() => void refetch()}>
          Retry
        </button>
      </div>
    );
  }
  if (data === undefined || isEmpty(data)) return <p>Nothing here yet</p>;
  return children(data);
}
