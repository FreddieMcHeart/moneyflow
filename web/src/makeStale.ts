import type { InvalidateQueryFilters, QueryClient } from '@tanstack/react-query';

/**
 * Makes queries stale after a write. The cancel comes first: a GET already in flight carries the old data,
 * and its answer would mark the query fresh again.
 */
export const makeStale = async (client: QueryClient, filters?: InvalidateQueryFilters) => {
  await client.cancelQueries(filters);
  await (filters ? client.invalidateQueries(filters) : client.invalidateQueries());
};
