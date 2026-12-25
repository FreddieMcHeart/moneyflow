import { describe, expect, it } from 'vitest';
import type { Salary, SalaryEffect } from '../api';
import { effectLines, removalLines, savedText } from './salaryText';

// MF-52/T3, behaviour 4, 5 and 6. Made-up data only.

const salary = (month: string | null = null, start: string | null = null): Salary => ({
  transaction_id: 's1', date: '2099-01-29', amount: '1000.00', currency: 'USD', amount_uah: null,
  description: 'Sample salary', month, start, months: ['2098-12', '2099-01', '2099-02'], suggested_month: '2099-02',
});

const effect = (over: Partial<SalaryEffect> = {}): SalaryEffect => ({
  month: '2099-02', start: '2099-01-29', month_start: '2099-01-29', start_changes: true,
  previous: { month: '2099-01', end: '2099-01-28' }, moved: 6, counted_month: '2099-02', ...over,
});

const NONE = { month: null, end: null };
const FIRST_OF_FEB = { start: '2099-02-01', month_start: '2099-02-01', previous: { month: '2099-01', end: '2099-01-31' } };
const KEEPS = { start_changes: false };

describe('effectLines: the start', () => {
  it('a new start: the month starts, the month before ends, the move', () => {
    expect(effectLines(salary(), effect())).toEqual([
      'February starts on 29 Jan', 'January ends on 28 Jan', '6 transactions move from January to February',
    ]);
  });

  it('a month before that runs on has no "ends" line', () => {
    expect(effectLines(salary(), effect({ previous: { month: '2099-01', end: null } }))).toEqual([
      'February starts on 29 Jan', '6 transactions move from January to February',
    ]);
  });

  it('no month before: no "ends" line and "move to February"', () => {
    expect(effectLines(salary(), effect({ previous: NONE }))).toEqual([
      'February starts on 29 Jan', '6 transactions move to February',
    ]);
  });

  it('answered for this month, the new start later than the stored one: ", not on" and "move back to"', () => {
    expect(effectLines(salary('2099-02', '2099-01-29'), effect(FIRST_OF_FEB))).toEqual([
      'February starts on 1 Feb, not on 29 Jan', 'January ends on 31 Jan', '6 transactions move back to January',
    ]);
  });

  it('answered for this month, the new start earlier than the stored one: no ", not on", "move from"', () => {
    expect(effectLines(salary('2099-02', '2099-02-01'), effect())).toEqual([
      'February starts on 29 Jan', 'January ends on 28 Jan', '6 transactions move from January to February',
    ]);
  });

  it('answered for another month: no ", not on" and "change their month"', () => {
    expect(effectLines(salary('2099-01', '2099-01-29'), effect(FIRST_OF_FEB))).toEqual([
      'February starts on 1 Feb', 'January ends on 31 Jan', '6 transactions change their month',
    ]);
  });

  it('the month keeps its start: the start line is that and no "ends" line', () => {
    expect(effectLines(salary(), effect({ ...KEEPS, moved: 0 }))).toEqual([
      'February keeps its start, 29 Jan', 'No other transactions move',
    ]);
  });

  it('the month keeps its start and rows move: "change their month"', () => {
    expect(effectLines(salary(), effect(KEEPS))).toEqual([
      'February keeps its start, 29 Jan', '6 transactions change their month',
    ]);
  });
});

describe('effectLines: moving back and the salary\'s own day', () => {
  const later = salary('2099-02', '2099-01-29');

  it('move back with no month before says "change their month"', () => {
    expect(effectLines(later, effect({ ...FIRST_OF_FEB, previous: NONE })).at(-1)).toBe('6 transactions change their month');
  });

  it('move back with no month before, one row: "changes its month"', () => {
    expect(effectLines(later, effect({ ...FIRST_OF_FEB, previous: NONE, moved: 1 })).at(-1)).toBe('1 transaction changes its month');
  });

  // a second income holds the month from 30 Jan once this salary moves to 1 Feb
  it('the day after "not on" is the salary\'s own start', () => {
    const got = effect({ start: '2099-02-01', month_start: '2099-01-30', previous: { month: '2099-01', end: '2099-01-29' } });
    expect(effectLines(later, got)[0]).toBe('February starts on 30 Jan, not on 29 Jan');
  });
});

describe('effectLines: the count', () => {
  const moveLine = (s: Salary, over: Partial<SalaryEffect>) => effectLines(s, effect(over)).at(-1);

  it('none', () => {
    expect(moveLine(salary(), { moved: 0 })).toBe('No other transactions move');
  });

  it('one, from the month before', () => {
    expect(moveLine(salary(), { moved: 1 })).toBe('1 transaction moves from January to February');
  });

  it('one, with no month before', () => {
    expect(moveLine(salary(), { moved: 1, previous: NONE })).toBe('1 transaction moves to February');
  });

  it('one, back', () => {
    expect(moveLine(salary('2099-02', '2099-01-29'), { ...FIRST_OF_FEB, moved: 1 })).toBe('1 transaction moves back to January');
  });

  it('one, every other case', () => {
    expect(moveLine(salary(), { ...KEEPS, moved: 1 })).toBe('1 transaction changes its month');
  });
});

describe('effectLines: the money counted elsewhere', () => {
  it('another month than the chosen one comes first', () => {
    const lines = effectLines(salary(), effect({ month: '2099-01', month_start: '2099-01-05', start: '2099-02-15', counted_month: '2099-02', ...KEEPS, moved: 0, previous: NONE }));
    expect(lines).toEqual(['The money is counted in February, by its day', 'January keeps its start, 5 Jan', 'No other transactions move']);
  });

  it('the chosen month adds no line', () => {
    expect(effectLines(salary(), effect({ ...KEEPS, moved: 0 }))).toHaveLength(2);
  });
});

describe('removalLines', () => {
  const answered = salary('2099-02', '2099-01-29');
  const removal = (over: Partial<SalaryEffect> = {}) =>
    effect({ start: null, month_start: null, previous: { month: '2099-01', end: null }, counted_month: null, ...over });
  const WAITS = 'The salary waits for a month again';

  it('the month goes away and the one before goes on: "move back to"', () => {
    expect(removalLines(answered, removal())).toEqual([WAITS, 'February goes away, January goes on', '6 transactions move back to January']);
  });

  it('the month goes away with none before: "change their month"', () => {
    expect(removalLines(answered, removal({ previous: NONE }))).toEqual([WAITS, 'February goes away', '6 transactions change their month']);
  });

  it('the month starts on another day', () => {
    expect(removalLines(answered, removal({ month_start: '2099-02-10' }))).toEqual([
      WAITS, 'February starts on 10 Feb, not on 29 Jan', '6 transactions change their month',
    ]);
  });

  it('the month keeps its start', () => {
    expect(removalLines(answered, removal({ month_start: '2099-01-29', start_changes: false, moved: 0 }))).toEqual([
      WAITS, 'February keeps its start, 29 Jan', 'No other transactions move',
    ]);
  });

  it('one row moves back', () => {
    expect(removalLines(answered, removal({ moved: 1 })).at(-1)).toBe('1 transaction moves back to January');
  });

  it('one row changes its month', () => {
    expect(removalLines(answered, removal({ moved: 1, previous: NONE })).at(-1)).toBe('1 transaction changes its month');
  });
});

describe('savedText', () => {
  it('after a save: the month and the day it counts from', () => {
    expect(savedText(effect())).toBe('February, from 29 Jan');
  });

  it('a second income: the day is the salary\'s own start, not the month\'s', () => {
    expect(savedText(effect({ start: '2099-02-12', month_start: '2099-01-29', start_changes: false }))).toBe('February, from 12 Feb');
  });

  it('after a removal: the salary waits', () => {
    expect(savedText(effect({ start: null, month_start: null, counted_month: null }))).toBe('The salary waits for a month again');
  });
});
