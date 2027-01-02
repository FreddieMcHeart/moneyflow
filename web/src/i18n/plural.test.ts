import { describe, expect, it } from 'vitest';
import { plural } from './plural';

const EN = { one: 'one', other: 'other' };
const RU = { one: 'one', few: 'few', many: 'many', other: 'other' };
const COUNTS = [0, 1, 2, 5, 11, 21, 22, 25, 111];

// One table per language: a single English count would pass against a function that always says 'other'.
describe('plural (MF-58/T3)', () => {
  it('English: one only for 1', () => {
    expect(COUNTS.map((n) => `${n} ${plural('en', n, EN)}`)).toEqual([
      '0 other',
      '1 one',
      '2 other',
      '5 other',
      '11 other',
      '21 other',
      '22 other',
      '25 other',
      '111 other',
    ]);
  });

  it('Russian: one, few and many', () => {
    expect(COUNTS.map((n) => `${n} ${plural('ru', n, RU)}`)).toEqual([
      '0 many',
      '1 one',
      '2 few',
      '5 many',
      '11 many',
      '21 one',
      '22 few',
      '25 many',
      '111 many',
    ]);
  });
});
