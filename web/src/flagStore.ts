import { useSyncExternalStore } from 'react';

export type Flags = Record<string, boolean>;

export function parseFlags(raw: string | null): Flags {
  try {
    const parsed: unknown = JSON.parse(raw ?? 'null');
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    return Object.fromEntries(Object.entries(parsed).filter((e): e is [string, boolean] => typeof e[1] === 'boolean'));
  } catch {
    return {};
  }
}

// One boolean per id under one localStorage key. Built like sidebar.ts.
export function flagStore(key: string): () => [Flags, (id: string, on: boolean) => void] {
  // When a write throws (private mode, blocked storage) the new value is kept here for this page load.
  let override: string | undefined;
  let cache: { raw: string | null; flags: Flags } | null = null;

  const readRaw = (): string | null => {
    if (override !== undefined) return override;
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  };

  // Cached by raw string, so the object is the same until the stored value changes.
  const getSnapshot = (): Flags => {
    const raw = readRaw();
    if (cache && cache.raw === raw) return cache.flags;
    cache = { raw, flags: parseFlags(raw) };
    return cache.flags;
  };

  const listeners = new Set<() => void>();
  const subscribe = (fn: () => void): (() => void) => {
    listeners.add(fn);
    return () => {
      listeners.delete(fn);
    };
  };

  const set = (id: string, on: boolean): void => {
    const raw = JSON.stringify({ ...getSnapshot(), [id]: on });
    try {
      localStorage.setItem(key, raw);
      override = undefined;
    } catch {
      override = raw;
    }
    listeners.forEach((fn) => fn());
  };

  return function useFlags() {
    return [useSyncExternalStore(subscribe, getSnapshot), set];
  };
}
