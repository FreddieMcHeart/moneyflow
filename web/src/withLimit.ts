import type { AccountRow, Money } from './api';
import { flagStore, type Flags } from './flagStore';

export const WITH_LIMIT_KEY = 'moneyflow-with-limit';

export type LimitChoice = Flags;

export const useWithLimit = flagStore(WITH_LIMIT_KEY);

// The page and the sidebar both print through this, so they can't disagree.
export function printedBalance(row: Pick<AccountRow, 'id' | 'balance' | 'available'>, choice: LimitChoice): { amount: Money | null; withLimit: boolean } {
  if (row.available !== null && Object.prototype.hasOwnProperty.call(choice, row.id) && choice[row.id]) return { amount: row.available, withLimit: true };
  return { amount: row.balance, withLimit: false };
}
