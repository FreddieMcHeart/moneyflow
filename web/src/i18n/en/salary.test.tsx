import { describe, expect, it } from 'vitest';
import { en } from '../en';

const t = en.salary;

describe('salary texts (MF-58/T4)', () => {
  it.each([
    [0, '0 transactions move', '0 transactions change their month'],
    [1, '1 transaction moves', '1 transaction changes its month'],
    [2, '2 transactions move', '2 transactions change their month'],
    [5, '5 transactions move', '5 transactions change their month'],
  ])('the count %i', (n, moves, changes) => {
    expect(t.movesFromTo(n, 1, 2)).toBe(`${moves} from January to February`);
    expect(t.movesTo(n, 2)).toBe(`${moves} to February`);
    expect(t.movesBack(n, 1)).toBe(`${moves} back to January`);
    expect(t.changeMonth(n)).toBe(changes);
  });

  it('the start, with and without another day', () => {
    expect(t.starts(2, '1 Feb')).toBe('February starts on 1 Feb');
    expect(t.startsNotOn(2, '1 Feb', '29 Jan')).toBe('February starts on 1 Feb, not on 29 Jan');
  });

  it('a month goes away, with and without one before', () => {
    expect(t.goesAway(2)).toBe('February goes away');
    expect(t.goesAwayGoesOn(2, 1)).toBe('February goes away, January goes on');
  });

  it('a day of the start, the salary day or not', () => {
    expect(t.dayItCame('29 Jan')).toBe('29 Jan, the day it came');
  });

  it('all twelve month names', () => {
    expect([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map((m) => t.monthYear(m, '2099'))).toEqual(
      ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'].map(
        (name) => `${name} 2099`,
      ),
    );
  });
});
