import { describe, expect, it } from 'vitest';
import { money } from '../format';
import { chipOf, noSpendingYet } from './cyclePanels';

const line = (plan: string, spent: string, left: string, count: number) =>
  ({ plan, spent, left, state: 'ok', count }) as unknown as Parameters<typeof chipOf>[0];

describe('noSpendingYet', () => {
  it('is true for count 0 and plan > 0', () => {
    expect(noSpendingYet({ plan: '100.00', count: 0 })).toBe(true);
  });
  it('is false for plan 0', () => {
    expect(noSpendingYet({ plan: '0.00', count: 0 })).toBe(false);
  });
  it('is false for count 2 with net zero spent', () => {
    expect(noSpendingYet({ plan: '100.00', count: 2 })).toBe(false);
  });
  it('is false for count 1', () => {
    expect(noSpendingYet({ plan: '100.00', count: 1 })).toBe(false);
  });
});

describe('chipOf with noSpendingYet', () => {
  it('returns the no-spending chip for count 0 and plan > 0', () => {
    expect(chipOf(line('100.00', '0.00', '100.00', 0), 'UAH')).toEqual({ text: 'no spending yet', cls: ' cchip-none' });
  });
  it('keeps the old chip for plan 0', () => {
    expect(chipOf(line('0.00', '0.00', '0.00', 0), 'UAH')).toEqual({ text: money('0.00', 'UAH') + ' left', cls: '' });
  });
  it('keeps the old chip for count 2 with net zero spent', () => {
    expect(chipOf(line('100.00', '0.00', '100.00', 2), 'UAH')).toEqual({ text: money('100.00', 'UAH') + ' left', cls: '' });
  });
  it('keeps the old chip for count 1', () => {
    expect(chipOf(line('100.00', '40.00', '60.00', 1), 'UAH')).toEqual({ text: money('60.00', 'UAH') + ' left', cls: '' });
  });
});

describe('chipOf paid within two hryvnias (MF-14)', () => {
  const paid = { text: 'paid', cls: ' cchip-paid' };
  it('exactly paid', () => {
    expect(chipOf(line('100.00', '100.00', '0.00', 1), 'UAH')).toEqual(paid);
  });
  it('just under 1.00', () => {
    expect(chipOf(line('100.00', '99.01', '0.99', 1), 'UAH')).toEqual(paid);
  });
  it('a few kopecks', () => {
    expect(chipOf(line('100.00', '99.95', '0.05', 1), 'UAH')).toEqual(paid);
  });
  it('exactly 1.00', () => {
    expect(chipOf(line('100.00', '99.00', '1.00', 1), 'UAH')).toEqual(paid);
  });
  it('just over 1.00', () => {
    expect(chipOf(line('100.00', '98.99', '1.01', 1), 'UAH')).toEqual(paid);
  });
  it('just under 2.00', () => {
    expect(chipOf(line('100.00', '98.01', '1.99', 1), 'UAH')).toEqual(paid);
  });
  it('exactly 2.00', () => {
    expect(chipOf(line('100.00', '98.00', '2.00', 1), 'UAH')).toEqual({ text: money('2.00', 'UAH') + ' left', cls: '' });
  });
  it('just over 2.00', () => {
    expect(chipOf(line('100.00', '97.99', '2.01', 1), 'UAH')).toEqual({ text: money('2.01', 'UAH') + ' left', cls: '' });
  });
  it('Credit category at 1.07', () => {
    expect(chipOf(line('5000.00', '4998.93', '1.07', 3), 'UAH')).toEqual(paid);
  });
  it('net-zero refunds', () => {
    expect(chipOf(line('0.50', '0.00', '0.50', 2), 'UAH')).toEqual({ text: money('0.50', 'UAH') + ' left', cls: '' });
  });
});
