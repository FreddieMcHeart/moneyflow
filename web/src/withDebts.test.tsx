import { cleanup, renderHook, act } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AccountsTotal } from './api';
import { WITH_DEBTS_KEY, printedTotal, useWithDebts } from './withDebts';

const total = (amount: string, debt?: string): AccountsTotal => ({
  amount,
  currency: 'UAH',
  rates: [],
  by_kind: [{ kind: 'bank', amount: '1.00' }, ...(debt === undefined ? [] : [{ kind: 'debt', amount: debt }])],
  left_out: [],
});

const hook = (use: typeof useWithDebts = useWithDebts) => renderHook(() => use()).result;

beforeEach(() => {
  localStorage.clear();
});
afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe('useWithDebts', () => {
  it('nothing stored means on', () => {
    expect(hook().current[0]).toBe(true);
  });

  it.each(['null', '[]', '{"total":"no"}', '{"total":'])('junk %s in storage means on', (junk) => {
    localStorage.setItem(WITH_DEBTS_KEY, junk);
    expect(hook().current[0]).toBe(true);
  });

  it('turning off is stored and stays after a reload', async () => {
    const result = hook();
    expect(result.current[0]).toBe(true);
    act(() => result.current[1](false));
    expect(result.current[0]).toBe(false);
    expect(JSON.parse(localStorage.getItem(WITH_DEBTS_KEY) ?? 'null')).toEqual({ total: false });
    vi.resetModules();
    const fresh = await import('./withDebts');
    expect(hook(fresh.useWithDebts).current[0]).toBe(false);
  });

  it('turning on again works', () => {
    localStorage.setItem(WITH_DEBTS_KEY, '{"total":false}');
    const result = hook();
    expect(result.current[0]).toBe(false);
    act(() => result.current[1](true));
    expect(result.current[0]).toBe(true);
    expect(JSON.parse(localStorage.getItem(WITH_DEBTS_KEY) ?? 'null')).toEqual({ total: true });
  });
});

describe('printedTotal', () => {
  it('on: the total unchanged, the debts named, nothing left out', () => {
    expect(printedTotal(total('60575.00', '3200.00'), true)).toEqual({ amount: '60575.00', debts: '3200.00', leftOut: null });
  });

  it('off: the total minus the debts, which are the part left out', () => {
    expect(printedTotal(total('60575.00', '3200.00'), false)).toEqual({ amount: '57375.00', debts: '3200.00', leftOut: '3200.00' });
  });

  it.each([
    ['0.30', '0.10', '0.20'],
    ['98765432.10', '1234567.89', '97530864.21'],
    ['1000000.01', '0.02', '999999.99'],
  ])('off: %s minus %s is exactly %s', (amount, debt, rest) => {
    expect(printedTotal(total(amount, debt), false).amount).toBe(rest);
  });

  it('off: a debt larger than the rest gives a negative amount', () => {
    expect(printedTotal(total('100.00', '250.50'), false).amount).toBe('-150.50');
  });

  it.each([
    ['no debt kind', undefined],
    ['a zero debt kind', '0.00'],
  ])('%s: debts null and the total unchanged, even when off', (_name, debt) => {
    expect(printedTotal(total('60575.00', debt), false)).toEqual({ amount: '60575.00', debts: null, leftOut: null });
  });
});
