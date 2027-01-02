import { describe, expect, it } from 'vitest';
import { cycle } from './cycle';

// the strings of the screen before the move, copied by hand
describe('the English texts of This cycle with a count or a choice (MF-58/T4)', () => {
  it.each([
    [0, '0 deposits so far', '0 deposits'],
    [1, '1 deposit so far', '1 deposit'],
    [2, '2 deposits so far', '2 deposits'],
    [5, '5 deposits so far', '5 deposits'],
  ])('the income card with %i deposits', (count, computer, phone) => {
    expect(cycle.depositsSoFar(count)).toBe(computer);
    expect(cycle.deposits(count)).toBe(phone);
  });

  it.each([
    [0, 'across 0 categories', '0 categories'],
    [1, 'across 1 categories', '1 categories'],
    [2, 'across 2 categories', '2 categories'],
    [5, 'across 5 categories', '5 categories'],
  ])('the plan card with %i categories', (count, computer, phone) => {
    expect(cycle.acrossCategories(count)).toBe(computer);
    expect(cycle.categories(count)).toBe(phone);
  });

  it.each([
    [0, '0 days to go', '0 tx', 'Show 0 more categories', '0% of plan'],
    [1, '1 days to go', '1 tx', 'Show 1 more categories', '1% of plan'],
    [2, '2 days to go', '2 tx', 'Show 2 more categories', '2% of plan'],
    [5, '5 days to go', '5 tx', 'Show 5 more categories', '5% of plan'],
  ])('the other counts at %i', (count, days, tx, more, pct) => {
    expect(cycle.daysToGo(count)).toBe(days);
    expect(cycle.tx(count)).toBe(tx);
    expect(cycle.showMore(count)).toBe(more);
    expect(cycle.pctOfPlan(count)).toBe(pct);
  });

  it.each([
    [0, '0 days late', 'in 0 days'],
    [1, '1 day late', 'in 1 day'],
    [2, '2 days late', 'in 2 days'],
    [5, '5 days late', 'in 5 days'],
  ])('a payment %i days away', (count, late, ahead) => {
    expect(cycle.daysLate(count)).toBe(late);
    expect(cycle.inDays(count)).toBe(ahead);
  });

  it.each([
    ['2099-01', 'January cycle'],
    ['2099-02', 'February cycle'],
    ['2099-03', 'March cycle'],
    ['2099-04', 'April cycle'],
    ['2099-05', 'May cycle'],
    ['2099-06', 'June cycle'],
    ['2099-07', 'July cycle'],
    ['2099-08', 'August cycle'],
    ['2099-09', 'September cycle'],
    ['2099-10', 'October cycle'],
    ['2099-11', 'November cycle'],
    ['2099-12', 'December cycle'],
    // no such month: the value as it came
    ['2099-13', '2099-13 cycle'],
  ])('the title of %s', (month, title) => {
    expect(cycle.title(month)).toBe(title);
  });

  it('the buttons of a line, closing and undoing', () => {
    expect(cycle.closeLabel('Rent')).toBe('Close Rent');
    expect(cycle.undoLabel('Rent')).toBe('Undo Rent');
    expect(cycle.closeFailed).toBe('Close failed, try again');
    expect(cycle.undoFailed).toBe('Undo failed, try again');
  });
});
