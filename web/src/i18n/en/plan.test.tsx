import { describe, expect, it } from 'vitest';
import { plan } from './plan';

describe('plan texts', () => {
  const left = (n: number) => Array.from({ length: n }, (_, i) => ({ month: `2026-0${i + 1}`, currency: i === 1 ? null : 'USD' }));

  it('names the months that were not changed', () => {
    expect(plan.notChanged(left(0))).toBeNull();
    expect(plan.notChanged(left(1))).toBe('Not changed: 2026-01 (plan in USD)');
    expect(plan.notChanged(left(2))).toBe('Not changed: 2026-01 (plan in USD), 2026-02 (plan in two lines)');
    expect(plan.notChanged(left(5))).toBe(
      'Not changed: 2026-01 (plan in USD), 2026-02 (plan in two lines), 2026-03 (plan in USD), 2026-04 (plan in USD), 2026-05 (plan in USD)',
    );
  });

  it('says how an amount changed', () => {
    expect(plan.changeLess('1', '2026-01')).toBe('1 less than 2026-01');
    expect(plan.changeMore('5', '2026-01')).toBe('5 more than 2026-01');
  });

  it('names a line with and without a subcategory', () => {
    expect(plan.editName('Food', '2026-01')).toBe('Edit Food, 2026-01');
    expect(plan.editName(null, '2026-01')).toBe('Edit No subcategory, 2026-01');
    expect(plan.amountDialog(null, '2026-01')).toBe('Plan amount for No subcategory, 2026-01');
    expect(plan.amountField('Food', '2026-01')).toBe('Amount for Food, 2026-01');
    expect(plan.dueDayName(null, null)).toBe('Due day for No subcategory: not set');
    expect(plan.dueDayName('Food', 5)).toBe('Due day for Food: day 5');
    expect(plan.dayChip(2)).toBe('day 2');
    expect(plan.dueDayLabel('Home', null)).toBe('Due day, Home · No subcategory');
    expect(plan.payoutName(null, '2026-01', null)).toBe('Payout date for No subcategory, 2026-01: not set');
    expect(plan.payoutName('Job', '2026-01', '5 Jan')).toBe('Payout date for Job, 2026-01: 5 Jan');
    expect(plan.payoutLabel(null, '2026-01')).toBe('Payout date, No subcategory, 2026-01');
  });

  it('fills the other sentences', () => {
    expect(plan.thisMonthNamed('Jan')).toBe('This month (Jan)');
    expect(plan.monthBeforeNamed('Dec')).toBe('The month before (Dec)');
    expect(plan.usdRate('2026-01-05', '40.00')).toBe(
      'USD lines are converted at the NBU rate of 2026-01-05: 40.00 UAH. Amounts for months ahead are estimates.',
    );
  });
});
