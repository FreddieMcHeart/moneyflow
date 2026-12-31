import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// MF-41/T2 (red): the choice store. A fresh copy of the module per test, so module state cannot leak.
async function fresh() {
  vi.resetModules();
  return await import('./sidebarAccounts');
}

const KEY = 'moneyflow-sidebar-accounts';
const stored = () => JSON.parse(localStorage.getItem(KEY) ?? 'null') as unknown;
const boom = () => {
  throw new Error('storage blocked');
};

beforeEach(() => {
  localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('parseChoice', () => {
  const cases: [string, string | null][] = [
    ['null (nothing stored)', null],
    ['broken JSON', '{"a":'],
    ['an array', '[true,false]'],
    ['a string', '"abc"'],
    ['a number', '5'],
    ['null inside JSON', 'null'],
  ];
  it.each(cases)('%s reads as no entries', async (_name, raw) => {
    const { parseChoice } = await fresh();
    expect(parseChoice(raw)).toEqual({});
  });

  it('keeps true and false entries and drops every other one', async () => {
    const { parseChoice } = await fresh();
    const raw = '{"a":true,"b":false,"c":"true","d":1,"e":0,"f":null,"g":{},"h":[true]}';
    expect(parseChoice(raw)).toEqual({ a: true, b: false });
  });
});

describe('isShown', () => {
  it('its own true entry shows a debt and an investment', async () => {
    const { isShown } = await fresh();
    expect(isShown({ id: 'p', kind: 'debt' }, { p: true })).toBe(true);
    expect(isShown({ id: 'i', kind: 'investment' }, { i: true })).toBe(true);
  });

  it('its own false entry hides a bank account that would show without it', async () => {
    const { isShown } = await fresh();
    expect(isShown({ id: 'b', kind: 'bank' }, {})).toBe(true);
    expect(isShown({ id: 'b', kind: 'bank' }, { b: false })).toBe(false);
  });

  it('without an entry bank and cash are shown, every other kind is not', async () => {
    const { isShown } = await fresh();
    const kinds = ['bank', 'cash', 'investment', 'debt', 'crypto'];
    const got = kinds.map((kind) => isShown({ id: 'x', kind: kind as 'bank' }, { other: true }));
    expect(got).toEqual([true, true, false, false, false]);
  });

  it('an id "constructor" with no entry of its own reads as no entry', async () => {
    const { isShown } = await fresh();
    expect(isShown({ id: 'constructor', kind: 'bank' }, {})).toBe(true);
    expect(isShown({ id: 'constructor', kind: 'debt' }, {})).toBe(false);
  });
});

describe('useSidebarAccounts', () => {
  it('takes the stored value on the first read, under moneyflow-sidebar-accounts', async () => {
    localStorage.setItem(KEY, '{"b-main":false}');
    const { useSidebarAccounts } = await fresh();
    const { result } = renderHook(() => useSidebarAccounts());
    expect(result.current[0]).toEqual({ 'b-main': false });
  });

  it('set writes at once and the choice follows', async () => {
    const { useSidebarAccounts } = await fresh();
    const { result } = renderHook(() => useSidebarAccounts());
    act(() => result.current[1]('p-bella', true));
    expect(stored()).toEqual({ 'p-bella': true });
    expect(result.current[0]).toEqual({ 'p-bella': true });
  });

  it('set keeps every other entry, also of an id the API no longer returns', async () => {
    localStorage.setItem(KEY, '{"gone-id":true,"b-main":false}');
    const { useSidebarAccounts } = await fresh();
    const { result } = renderHook(() => useSidebarAccounts());
    act(() => result.current[1]('b-main', true));
    act(() => result.current[1]('cash-1', false));
    expect(stored()).toEqual({ 'gone-id': true, 'b-main': true, 'cash-1': false });
  });

  it('set re-renders every user of the hook', async () => {
    const { useSidebarAccounts } = await fresh();
    const a = renderHook(() => useSidebarAccounts());
    const b = renderHook(() => useSidebarAccounts());
    act(() => a.result.current[1]('b-main', false));
    expect(b.result.current[0]).toEqual({ 'b-main': false });
  });

  it('a read that throws reads as no entries', async () => {
    const getItem = vi.fn(boom);
    vi.stubGlobal('localStorage', { getItem, setItem: boom, removeItem: boom, clear: boom });
    const { useSidebarAccounts } = await fresh();
    const { result } = renderHook(() => useSidebarAccounts());
    expect(getItem).toHaveBeenCalledWith(KEY);
    expect(result.current[0]).toEqual({});
  });

  it('a write that throws keeps the choice until the page is reloaded', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null, setItem: boom, removeItem: boom, clear: () => undefined });
    const first = await fresh();
    const { result } = renderHook(() => first.useSidebarAccounts());
    act(() => result.current[1]('b-main', false));
    act(() => result.current[1]('p-bella', true));
    expect(result.current[0]).toEqual({ 'b-main': false, 'p-bella': true });
    const reloaded = await fresh();
    expect(renderHook(() => reloaded.useSidebarAccounts()).result.current[0]).toEqual({});
  });
});

describe('useWithLimit next to useSidebarAccounts', () => {
  it("neither touches the other's key", async () => {
    const { useSidebarAccounts } = await fresh();
    const { useWithLimit } = await import('./withLimit');
    const { result } = renderHook(() => ({ shown: useSidebarAccounts(), limit: useWithLimit() }));
    act(() => result.current.shown[1]('b-main', false));
    act(() => result.current.limit[1]('b-every', true));
    expect(stored()).toEqual({ 'b-main': false });
    expect(JSON.parse(localStorage.getItem('moneyflow-with-limit') ?? 'null')).toEqual({ 'b-every': true });
    expect(result.current.shown[0]).toEqual({ 'b-main': false });
    expect(result.current.limit[0]).toEqual({ 'b-every': true });
  });
});

// Row 99 (red): which number the card shows big.
const NUMBER_KEY = 'moneyflow-sidebar-number';

describe('parseNumber', () => {
  it('the key is moneyflow-sidebar-number', async () => {
    const { SIDEBAR_NUMBER_KEY } = await fresh();
    expect(SIDEBAR_NUMBER_KEY).toBe(NUMBER_KEY);
  });

  it.each(['total', 'bank', 'cash', 'investment', 'debt'])('the raw string %s is the value', async (raw) => {
    const { parseNumber } = await fresh();
    expect(parseNumber(raw)).toBe(raw);
  });

  const odd: [string, string | null][] = [
    ['null (nothing stored)', null],
    ['an empty string', ''],
    ['an unknown word', 'crypto'],
    ['another case', 'Bank'],
    ['toString', 'toString'],
    ['__proto__', '__proto__'],
    ['a JSON string', '"bank"'],
  ];
  it.each(odd)('%s reads as total', async (_name, raw) => {
    const { parseNumber } = await fresh();
    expect(parseNumber(raw)).toBe('total');
  });
});

describe('useSidebarNumber', () => {
  it('takes the stored value on the first read', async () => {
    localStorage.setItem(NUMBER_KEY, 'cash');
    const { useSidebarNumber } = await fresh();
    expect(renderHook(() => useSidebarNumber()).result.current[0]).toBe('cash');
  });

  it('set writes the raw string at once and every user of the hook follows', async () => {
    const { useSidebarNumber } = await fresh();
    const a = renderHook(() => useSidebarNumber());
    const b = renderHook(() => useSidebarNumber());
    act(() => a.result.current[1]('debt'));
    expect(localStorage.getItem(NUMBER_KEY)).toBe('debt');
    expect(a.result.current[0]).toBe('debt');
    expect(b.result.current[0]).toBe('debt');
  });

  it('a read that throws reads as total', async () => {
    vi.stubGlobal('localStorage', { getItem: boom, setItem: boom, removeItem: boom, clear: boom });
    const { useSidebarNumber } = await fresh();
    expect(renderHook(() => useSidebarNumber()).result.current[0]).toBe('total');
  });

  it('a write that throws keeps the number until the page is reloaded', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null, setItem: boom, removeItem: boom, clear: () => undefined });
    const first = await fresh();
    const { result } = renderHook(() => first.useSidebarNumber());
    act(() => result.current[1]('investment'));
    expect(result.current[0]).toBe('investment');
    const reloaded = await fresh();
    expect(renderHook(() => reloaded.useSidebarNumber()).result.current[0]).toBe('total');
  });
});
