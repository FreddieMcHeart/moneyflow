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

// One value under one localStorage key, parsed from the raw string. Built like sidebar.ts.
export function deviceStore<T>(key: string, parse: (raw: string | null) => T) {
  // When a write throws (private mode, blocked storage) the new value is kept here for this page load.
  let override: string | undefined;
  let cache: { raw: string | null; value: T } | null = null;

  const readRaw = (): string | null => {
    if (override !== undefined) return override;
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  };

  // Cached by raw string, so the value is the same object until the stored string changes.
  const get = (): T => {
    const raw = readRaw();
    if (cache && cache.raw === raw) return cache.value;
    cache = { raw, value: parse(raw) };
    return cache.value;
  };

  const listeners = new Set<() => void>();
  const subscribe = (fn: () => void): (() => void) => {
    listeners.add(fn);
    return () => {
      listeners.delete(fn);
    };
  };

  const write = (raw: string): void => {
    try {
      localStorage.setItem(key, raw);
      override = undefined;
    } catch {
      override = raw;
    }
    listeners.forEach((fn) => fn());
  };

  return { get, write, useValue: (): T => useSyncExternalStore(subscribe, get) };
}

// One boolean per id under one localStorage key.
export function flagStore(key: string): () => [Flags, (id: string, on: boolean) => void] {
  const store = deviceStore(key, parseFlags);
  const set = (id: string, on: boolean): void => store.write(JSON.stringify({ ...store.get(), [id]: on }));

  return function useFlags() {
    return [store.useValue(), set];
  };
}
