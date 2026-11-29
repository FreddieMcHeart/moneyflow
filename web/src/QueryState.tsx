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

// Stub: real behaviour lands in the implementation step.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function QueryState<T>(_props: QueryStateProps<T>): ReactNode {
  return null;
}
