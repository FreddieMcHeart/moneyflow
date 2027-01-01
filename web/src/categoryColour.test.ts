import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Meta } from './api';
import * as colourModule from './categoryColour';
import { useCategoryColour } from './categoryColour';
import { catVars } from './palette';

const META: Meta = {
  months: ['2099-01'],
  open_month: '2099-01',
  categories: ['Food', 'Kids'],
  to_review_count: 0,
  today: '2099-01-10',
  category_colours: { Food: '#e8a87c' }, waiting_salaries: [], months_by: 'salary',
};

const okFetch = () =>
  Promise.resolve(new Response(JSON.stringify(META), { status: 200, headers: { 'content-type': 'application/json' } }));

function setup(seed: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (seed) client.setQueryData(['meta'], META);
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client }, children);
  return renderHook(() => useCategoryColour(), { wrapper });
}

afterEach(() => vi.unstubAllGlobals());

describe('useCategoryColour', () => {
  it('returns catVars of the stored hex for a category that has one (hit)', async () => {
    vi.stubGlobal('fetch', okFetch);
    const { result } = setup(true);
    await waitFor(() => expect(result.current('Food')).toEqual(catVars('#e8a87c')));
  });

  it('returns catVars(undefined) for a category without a colour (miss)', async () => {
    vi.stubGlobal('fetch', okFetch);
    const { result } = setup(true);
    await waitFor(() => expect(result.current('Kids')).toEqual(catVars(undefined)));
  });

  it('returns catVars(undefined) while the meta is not loaded', () => {
    vi.stubGlobal('fetch', () => new Promise<Response>(() => undefined));
    const { result } = setup(false);
    expect(result.current('Food')).toEqual(catVars(undefined));
  });

  it('no longer exports CAT_NONE', () => {
    expect('CAT_NONE' in colourModule).toBe(false);
  });
});
