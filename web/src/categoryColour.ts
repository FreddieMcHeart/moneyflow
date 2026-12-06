import { useQuery } from '@tanstack/react-query';
import { getMeta } from './api';

export const CAT_NONE = 'var(--cat-none)';

// Colour of a category from the cached ['meta'] query (App fetches it; enabled:false only subscribes, so a screen adds no request); neutral while meta is loading or has no colour for the name.
export function useCategoryColour(): (category: string) => string {
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta, enabled: false });
  const colours = meta.data?.category_colours;
  return (category: string) => colours?.[category] ?? CAT_NONE;
}
