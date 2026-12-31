import { describe, expect, it } from 'vitest';
import { KIND_NAMES, kindSum } from './accountKinds';
import type { AccountsTotal } from './api';
import { balance } from './format';

const total = (by_kind: AccountsTotal['by_kind'], currency = 'UAH'): AccountsTotal => ({
  amount: '57275.00',
  currency,
  rates: [],
  by_kind,
  left_out: [],
});

describe('KIND_NAMES', () => {
  it('is the four kinds with their names, in order', () => {
    expect(KIND_NAMES).toEqual([
      ['bank', 'Bank accounts'],
      ['cash', 'Cash'],
      ['investment', 'Investments'],
      ['debt', 'Owed to me'],
    ]);
  });
});

describe('kindSum', () => {
  const BY_KIND = [
    { kind: 'bank', amount: '100.00' },
    { kind: 'cash', amount: '20.00' },
    { kind: 'investment', amount: '3000.00' },
    { kind: 'debt', amount: '4.00' },
  ];

  it.each([
    ['bank', '100.00'],
    ['cash', '20.00'],
    ['investment', '3000.00'],
    ['debt', '4.00'],
  ] as const)("%s is its own by_kind amount in the total's currency", (kind, amount) => {
    expect(kindSum(total(BY_KIND, 'USD'), kind)).toBe(balance(amount, 'USD'));
  });

  it('a kind missing in by_kind gives 0.00', () => {
    const got = kindSum(total([{ kind: 'bank', amount: '100.00' }]), 'debt');
    expect(got).toBe(balance('0', 'UAH'));
    expect(got).toContain('0.00');
  });
});
