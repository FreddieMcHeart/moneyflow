import { useMemo, useSyncExternalStore } from 'react';

// MF-30: the sidebar's open/collapsed state and width, kept in localStorage next to the theme (spec rule 2).
export const SIDEBAR_KEY = 'moneyflow-sidebar';
export const SIDEBAR_MIN = 200;
export const SIDEBAR_DEFAULT = 224;
export const SIDEBAR_MAX = 288;
export const SIDEBAR_COLLAPSED = 64;

export type SidebarState = { collapsed: boolean; width: number };

export type DragStart = 'open' | 'collapsed';
export type DragTarget = { collapsed: true } | { collapsed: false; width: number };

// Spec §10 rule 1: the threshold is fixed by where the drag started.
export function collapseThreshold(start: DragStart, openWidth: number): number {
  return start === 'open' ? openWidth / 2 : (openWidth + SIDEBAR_COLLAPSED) / 2;
}

export function dragTarget(start: DragStart, edge: number, openWidth: number): DragTarget {
  if (!Number.isFinite(edge)) return start === 'collapsed' ? { collapsed: true } : { collapsed: false, width: openWidth };
  if (edge < collapseThreshold(start, openWidth)) return { collapsed: true };
  return { collapsed: false, width: start === 'open' ? clampWidth(edge) : openWidth };
}

export function clampWidth(n: number): number {
  if (!Number.isFinite(n)) return SIDEBAR_DEFAULT;
  return Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, Math.round(n)));
}

// Total: bad JSON or wrong types fall back field by field.
export function parseSidebar(raw: string | null): SidebarState {
  let obj: { collapsed?: unknown; width?: unknown } | null = null;
  if (raw !== null) {
    try {
      const parsed: unknown = JSON.parse(raw);
      if (parsed !== null && typeof parsed === 'object') obj = parsed as { collapsed?: unknown; width?: unknown };
    } catch {
      obj = null;
    }
  }
  return {
    collapsed: obj?.collapsed === true,
    width: typeof obj?.width === 'number' ? clampWidth(obj.width) : SIDEBAR_DEFAULT,
  };
}

// When a write throws (private mode, blocked storage) the new value is kept here for this page load.
let override: string | null | undefined;
let cache: { raw: string | null; state: SidebarState } | null = null;

function readRaw(): string | null {
  if (override !== undefined) return override;
  try {
    return localStorage.getItem(SIDEBAR_KEY);
  } catch {
    return null;
  }
}

// Cached by raw string, so the object is the same until the stored value changes.
function getSnapshot(): SidebarState {
  const raw = readRaw();
  if (cache && cache.raw === raw) return cache.state;
  cache = { raw, state: parseSidebar(raw) };
  return cache.state;
}

const listeners = new Set<() => void>();
function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

function write(next: SidebarState): void {
  const raw = JSON.stringify(next);
  try {
    localStorage.setItem(SIDEBAR_KEY, raw);
    override = undefined;
  } catch {
    override = raw;
  }
  listeners.forEach((fn) => fn());
}

const setters = {
  setCollapsed(c: boolean): void {
    write({ ...getSnapshot(), collapsed: c });
  },
  setWidth(n: number): void {
    write({ ...getSnapshot(), width: clampWidth(n) });
  },
};

export function useSidebar(): [SidebarState, { setCollapsed(c: boolean): void; setWidth(n: number): void }] {
  const state = useSyncExternalStore(subscribe, getSnapshot);
  return useMemo(() => [state, setters], [state]);
}
