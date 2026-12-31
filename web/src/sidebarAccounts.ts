import { KIND_NAMES } from './accountKinds';
import type { AccountRow } from './api';
import { deviceStore, flagStore, parseFlags, type Flags } from './flagStore';

// MF-41: which accounts the sidebar lists, only the ones the user switched.
export const SIDEBAR_ACCOUNTS_KEY = 'moneyflow-sidebar-accounts';

export type AccountChoice = Flags;

export const parseChoice: (raw: string | null) => AccountChoice = parseFlags;

export function isShown(account: Pick<AccountRow, 'id' | 'kind'>, choice: AccountChoice): boolean {
  if (Object.prototype.hasOwnProperty.call(choice, account.id)) return choice[account.id];
  return account.kind === 'bank' || account.kind === 'cash';
}

export const useSidebarAccounts = flagStore(SIDEBAR_ACCOUNTS_KEY);

// Which sum the sidebar shows big, apart from the ticks
export const SIDEBAR_NUMBER_KEY = 'moneyflow-sidebar-number';

export type BigNumber = 'total' | AccountRow['kind'];

export function parseNumber(raw: string | null): BigNumber {
  const known: BigNumber[] = ['total', ...KIND_NAMES.map(([kind]) => kind)];
  return known.find((n) => n === raw) ?? 'total';
}

const numberStore = deviceStore(SIDEBAR_NUMBER_KEY, parseNumber);

export function useSidebarNumber(): [BigNumber, (n: BigNumber) => void] {
  return [numberStore.useValue(), numberStore.write];
}
