import type { AccountRow, AccountsTotal } from './api';
import { balance } from './format';
import { texts } from './i18n';

// The name is read from the texts when it is used.
const named = (kind: AccountRow['kind']) =>
  Object.defineProperty([kind], 1, { enumerable: true, get: () => texts().accountKinds[kind] }) as unknown as readonly [AccountRow['kind'], string];

export const KIND_NAMES: readonly (readonly [AccountRow['kind'], string])[] = [named('bank'), named('cash'), named('investment'), named('debt')];

export const kindSum = (total: AccountsTotal, kind: AccountRow['kind']): string =>
  balance(total.by_kind.find((k) => k.kind === kind)?.amount ?? '0', total.currency);
