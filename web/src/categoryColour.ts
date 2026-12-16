import type { CSSProperties } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getMeta } from './api';
import { catVars } from './palette';

function useStored(): (category: string) => string | undefined {
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta, enabled: false });
  const colours = meta.data?.category_colours;
  return (category: string) => colours?.[category];
}

// Style of a category from the cached ['meta'] query (App fetches it; enabled:false only subscribes, so a screen adds no request): the --cat-* custom properties of its stored colour; neutral while meta is loading or has no colour for the name.
export function useCategoryColour(): (category: string) => CSSProperties {
  const stored = useStored();
  return (category: string) => catVars(stored(category));
}

// The plain stored hex, for the donut slices and legend swatches (T3 moves them to catVars).
export function useCategoryHex(): (category: string) => string | undefined {
  return useStored();
}
