import type { AccountRow } from './api';
import { flagStore, parseFlags, type Flags } from './flagStore';

// MF-41: which accounts the sidebar lists, only the ones the user switched.
export const SIDEBAR_ACCOUNTS_KEY = 'moneyflow-sidebar-accounts';

export type AccountChoice = Flags;

export const parseChoice: (raw: string | null) => AccountChoice = parseFlags;

export function isShown(account: Pick<AccountRow, 'id' | 'kind'>, choice: AccountChoice): boolean {
  if (Object.prototype.hasOwnProperty.call(choice, account.id)) return choice[account.id];
  return account.kind === 'bank' || account.kind === 'cash';
}

export const useSidebarAccounts = flagStore(SIDEBAR_ACCOUNTS_KEY);
