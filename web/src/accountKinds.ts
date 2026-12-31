import type { AccountRow, AccountsTotal } from './api';
import { balance } from './format';

export const KIND_NAMES: readonly (readonly [AccountRow['kind'], string])[] = [
  ['bank', 'Bank accounts'],
  ['cash', 'Cash'],
  ['investment', 'Investments'],
  ['debt', 'Owed to me'],
];

export const kindSum = (total: AccountsTotal, kind: AccountRow['kind']): string =>
  balance(total.by_kind.find((k) => k.kind === kind)?.amount ?? '0', total.currency);
