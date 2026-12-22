import { useSyncExternalStore } from 'react';
import type { AccountRow } from './api';

// MF-41: which accounts the sidebar lists, only the ones the user switched. Built like sidebar.ts.
export const SIDEBAR_ACCOUNTS_KEY = 'moneyflow-sidebar-accounts';

export type AccountChoice = Record<string, boolean>;

export function parseChoice(raw: string | null): AccountChoice {
  try {
    const parsed: unknown = JSON.parse(raw ?? 'null');
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    return Object.fromEntries(Object.entries(parsed).filter((e): e is [string, boolean] => typeof e[1] === 'boolean'));
  } catch {
    return {};
  }
}

export function isShown(account: Pick<AccountRow, 'id' | 'kind'>, choice: AccountChoice): boolean {
  if (Object.prototype.hasOwnProperty.call(choice, account.id)) return choice[account.id];
  return account.kind === 'bank' || account.kind === 'cash';
}

// When a write throws (private mode, blocked storage) the new value is kept here for this page load.
let override: string | undefined;
let cache: { raw: string | null; choice: AccountChoice } | null = null;

function readRaw(): string | null {
  if (override !== undefined) return override;
  try {
    return localStorage.getItem(SIDEBAR_ACCOUNTS_KEY);
  } catch {
    return null;
  }
}

// Cached by raw string, so the object is the same until the stored value changes.
function getSnapshot(): AccountChoice {
  const raw = readRaw();
  if (cache && cache.raw === raw) return cache.choice;
  cache = { raw, choice: parseChoice(raw) };
  return cache.choice;
}

const listeners = new Set<() => void>();
function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

function set(id: string, shown: boolean): void {
  const raw = JSON.stringify({ ...getSnapshot(), [id]: shown });
  try {
    localStorage.setItem(SIDEBAR_ACCOUNTS_KEY, raw);
    override = undefined;
  } catch {
    override = raw;
  }
  listeners.forEach((fn) => fn());
}

export function useSidebarAccounts(): [AccountChoice, (id: string, shown: boolean) => void] {
  return [useSyncExternalStore(subscribe, getSnapshot), set];
}
