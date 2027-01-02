import type { AccountsTotal, Money } from './api';
import { flagStore } from './flagStore';
import { fromKopecks, isZero, toKopecks } from './format';

export const WITH_DEBTS_KEY = 'moneyflow-with-debts';

const useFlags = flagStore(WITH_DEBTS_KEY);

export function useWithDebts(): [boolean, (on: boolean) => void] {
  const [flags, set] = useFlags();
  return [flags.total ?? true, (on) => set('total', on)];
}

// The page and the sidebar both print through this, so they can't disagree.
export function printedTotal(total: AccountsTotal, withDebts: boolean): { amount: Money; debts: Money | null; leftOut: Money | null } {
  const debts = total.by_kind.find((k) => k.kind === 'debt')?.amount;
  if (debts === undefined || isZero(debts)) return { amount: total.amount, debts: null, leftOut: null };
  if (withDebts) return { amount: total.amount, debts, leftOut: null };
  return { amount: fromKopecks(toKopecks(total.amount) - toKopecks(debts)), debts, leftOut: debts };
}