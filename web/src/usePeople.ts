import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { ApiError, getPeople } from './api';

// One list for the People page and the badge on its link.
export function usePeople(enabled: boolean) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ['people'], queryFn: getPeople, enabled });
  // 403: this person is no owner any more, so meta says what they can see now
  const refused = query.error instanceof ApiError && query.error.status === 403;
  useEffect(() => {
    if (refused) void client.invalidateQueries({ queryKey: ['meta'] });
  }, [refused, client]);
  return query;
}
