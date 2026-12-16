import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  SIDEBAR_COLLAPSED,
  SIDEBAR_DEFAULT,
  SIDEBAR_KEY,
  SIDEBAR_MAX,
  SIDEBAR_MIN,
  clampWidth,
  collapseThreshold,
  dragTarget,
  parseSidebar,
} from './sidebar';

// MF-30/T1 (red): the store of spec rule 2. One it() per boundary.
// The hook tests load a fresh copy of the module each time (vi.resetModules), so module state cannot leak between tests.
async function fresh() {
  vi.resetModules();
  return await import('./sidebar');
}

describe('constants', () => {
  it('hold the spec values', () => {
    expect(SIDEBAR_KEY).toBe('moneyflow-sidebar');
    expect([SIDEBAR_MIN, SIDEBAR_DEFAULT, SIDEBAR_MAX, SIDEBAR_COLLAPSED]).toEqual([200, 224, 288, 64]);
  });
});

describe('clampWidth', () => {
  it('199 -> 200 (below min)', () => expect(clampWidth(199)).toBe(200));
  it('200 stays 200 (min edge)', () => expect(clampWidth(200)).toBe(200));
  it('288 stays 288 (max edge)', () => expect(clampWidth(288)).toBe(288));
  it('289 -> 288 (above max)', () => expect(clampWidth(289)).toBe(288));
  it('224.6 -> 225 (rounded)', () => expect(clampWidth(224.6)).toBe(225));
  it('NaN -> 224 (default)', () => expect(clampWidth(NaN)).toBe(224));
  it('Infinity -> 224 (not finite means default, not max)', () => expect(clampWidth(Infinity)).toBe(224));
});

describe('parseSidebar', () => {
  it('null -> collapsed false, width 224', () => expect(parseSidebar(null)).toEqual({ collapsed: false, width: 224 }));
  it('"abc" (bad JSON) -> collapsed false, width 224', () => expect(parseSidebar('abc')).toEqual({ collapsed: false, width: 224 }));
  it('collapsed "true" (a string) is not true; the width still counts', () =>
    expect(parseSidebar('{"collapsed":"true","width":250}')).toEqual({ collapsed: false, width: 250 }));
  it('a missing width -> 224, collapsed kept', () => expect(parseSidebar('{"collapsed":true}')).toEqual({ collapsed: true, width: 224 }));
  it('collapsed true with width 300 -> true, 288', () =>
    expect(parseSidebar('{"collapsed":true,"width":300}')).toEqual({ collapsed: true, width: 288 }));
});

describe('useSidebar', () => {
  beforeEach(() => {
    localStorage.clear();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it('first read with nothing stored is open at 224', async () => {
    const { useSidebar } = await fresh();
    const { result } = renderHook(() => useSidebar());
    expect(result.current[0]).toEqual({ collapsed: false, width: 224 });
  });

  it('first read takes the stored value synchronously', async () => {
    localStorage.setItem(SIDEBAR_KEY, JSON.stringify({ collapsed: true, width: 250 }));
    const { useSidebar } = await fresh();
    const { result } = renderHook(() => useSidebar());
    expect(result.current[0]).toEqual({ collapsed: true, width: 250 });
  });

  it('setCollapsed writes JSON under moneyflow-sidebar and the state follows', async () => {
    const { useSidebar } = await fresh();
    const { result } = renderHook(() => useSidebar());
    act(() => result.current[1].setCollapsed(true));
    expect(JSON.parse(localStorage.getItem('moneyflow-sidebar') ?? 'null')).toEqual({ collapsed: true, width: 224 });
    expect(result.current[0].collapsed).toBe(true);
  });

  it('setWidth clamps, writes JSON under moneyflow-sidebar and the state follows', async () => {
    const { useSidebar } = await fresh();
    const { result } = renderHook(() => useSidebar());
    act(() => result.current[1].setWidth(300));
    expect(JSON.parse(localStorage.getItem('moneyflow-sidebar') ?? 'null')).toEqual({ collapsed: false, width: 288 });
    expect(result.current[0].width).toBe(288);
  });

  it('a change in one hook notifies another hook', async () => {
    const { useSidebar } = await fresh();
    const a = renderHook(() => useSidebar());
    const b = renderHook(() => useSidebar());
    act(() => a.result.current[1].setCollapsed(true));
    expect(b.result.current[0].collapsed).toBe(true);
  });

  it('a localStorage that throws is survived and the state still changes for the page', async () => {
    const boom = () => {
      throw new Error('storage blocked');
    };
    vi.stubGlobal('localStorage', { getItem: boom, setItem: boom, removeItem: boom, clear: boom });
    const { useSidebar } = await fresh();
    const { result } = renderHook(() => useSidebar());
    expect(() => act(() => result.current[1].setCollapsed(true))).not.toThrow();
    expect(result.current[0].collapsed).toBe(true);
  });

  it('the snapshot object is the same between two reads with no change', async () => {
    const { useSidebar } = await fresh();
    const { result, rerender } = renderHook(() => useSidebar());
    const first = result.current[0];
    rerender();
    expect(result.current[0]).toBe(first);
    act(() => result.current[1].setWidth(250));
    const second = result.current[0];
    rerender();
    expect(result.current[0]).toBe(second);
    expect(second).not.toBe(first);
  });
});

// MF-30/T3 (red): spec §10 rule 1 (Fork 10.1). One it() per boundary.
describe('collapseThreshold (§10 rule 1)', () => {
  it('open, stored 224 -> 112 (half the open width)', () => expect(collapseThreshold('open', 224)).toBe(112));
  it('open, stored 200 -> 100', () => expect(collapseThreshold('open', 200)).toBe(100));
  it('collapsed, stored 224 -> 144 ((224 + 64) / 2)', () => expect(collapseThreshold('collapsed', 224)).toBe(144));
  it('collapsed, stored 288 -> 176', () => expect(collapseThreshold('collapsed', 288)).toBe(176));
});

describe('dragTarget from open (§10 rule 1)', () => {
  it('stored 200: edge 99 -> collapsed', () => expect(dragTarget('open', 99, 200)).toEqual({ collapsed: true }));
  it('stored 200: edge 100 (exactly the threshold) stays open at 200', () =>
    expect(dragTarget('open', 100, 200)).toEqual({ collapsed: false, width: 200 }));
  it('stored 224: edge 111 -> collapsed', () => expect(dragTarget('open', 111, 224)).toEqual({ collapsed: true }));
  it('stored 224: edge 112 (exactly the threshold) -> open 200', () =>
    expect(dragTarget('open', 112, 224)).toEqual({ collapsed: false, width: 200 }));
  it('stored 224: edge 150 -> open 200 (clamped up)', () =>
    expect(dragTarget('open', 150, 224)).toEqual({ collapsed: false, width: 200 }));
  it('stored 224: edge 250 -> open 250', () => expect(dragTarget('open', 250, 224)).toEqual({ collapsed: false, width: 250 }));
  it('stored 224: edge 400 -> open 288 (clamped down)', () =>
    expect(dragTarget('open', 400, 224)).toEqual({ collapsed: false, width: 288 }));
  it('stored 288: edge 143 -> collapsed', () => expect(dragTarget('open', 143, 288)).toEqual({ collapsed: true }));
  it('stored 288: edge 144 -> open 200', () => expect(dragTarget('open', 144, 288)).toEqual({ collapsed: false, width: 200 }));
  it('a non-finite edge (NaN) returns the start state: open at the stored width', () =>
    expect(dragTarget('open', NaN, 250)).toEqual({ collapsed: false, width: 250 }));
});

describe('dragTarget from collapsed (§10 rule 1)', () => {
  it('stored 224: edge 143 -> collapsed', () => expect(dragTarget('collapsed', 143, 224)).toEqual({ collapsed: true }));
  it('stored 224: edge 144 (exactly the threshold) -> open at the stored 224', () =>
    expect(dragTarget('collapsed', 144, 224)).toEqual({ collapsed: false, width: 224 }));
  it('stored 224: edge 300 -> open at the stored 224 (not 288)', () =>
    expect(dragTarget('collapsed', 300, 224)).toEqual({ collapsed: false, width: 224 }));
  it('stored 200: edge 131 -> collapsed', () => expect(dragTarget('collapsed', 131, 200)).toEqual({ collapsed: true }));
  it('stored 200: edge 132 -> open 200', () => expect(dragTarget('collapsed', 132, 200)).toEqual({ collapsed: false, width: 200 }));
  it('stored 288: edge 175 -> collapsed', () => expect(dragTarget('collapsed', 175, 288)).toEqual({ collapsed: true }));
  it('stored 288: edge 176 -> open 288', () => expect(dragTarget('collapsed', 176, 288)).toEqual({ collapsed: false, width: 288 }));
  it('a non-finite edge (Infinity) returns the start state: collapsed', () =>
    expect(dragTarget('collapsed', Infinity, 224)).toEqual({ collapsed: true }));
});
