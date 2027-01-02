import { MONTHS_LONG } from './monthNames';
import { plural } from '../plural';

// month is 1 to 12
const name = (month: number): string => MONTHS_LONG[month - 1] ?? '';

const moves = (count: number): string =>
  plural('en', count, { one: `${count} transaction moves`, other: `${count} transactions move` });

export const salary = {
  monthYear: (month: number, year: string) => `${name(month)} ${year}`,
  waits: 'The salary waits for a month again',
  countedIn: (month: number) => `The money is counted in ${name(month)}, by its day`,
  starts: (month: number, day: string) => `${name(month)} starts on ${day}`,
  startsNotOn: (month: number, day: string, notOn: string) => `${name(month)} starts on ${day}, not on ${notOn}`,
  ends: (month: number, day: string) => `${name(month)} ends on ${day}`,
  keepsStart: (month: number, day: string) => `${name(month)} keeps its start, ${day}`,
  noneMove: 'No other transactions move',
  movesFromTo: (count: number, from: number, to: number) => `${moves(count)} from ${name(from)} to ${name(to)}`,
  movesTo: (count: number, to: number) => `${moves(count)} to ${name(to)}`,
  movesBack: (count: number, to: number) => `${moves(count)} back to ${name(to)}`,
  changeMonth: (count: number) =>
    plural('en', count, { one: `${count} transaction changes its month`, other: `${count} transactions change their month` }),
  goesAway: (month: number) => `${name(month)} goes away`,
  goesAwayGoesOn: (month: number, before: number) => `${name(month)} goes away, ${name(before)} goes on`,
  savedFrom: (month: number, day: string) => `${name(month)}, from ${day}`,
  saveFailed: 'Save failed',
  counting: 'Counting what changes…',
  removeTitle: 'Remove the month of this salary?',
  whichMonth: 'Which month is this salary for?',
  about: (description: string, amount: string, day: string) => `${description} · ${amount} · came ${day}`,
  remove: 'Remove',
  countsFrom: 'Counts from',
  dayItCame: (day: string) => `${day}, the day it came`,
  removeMonth: 'Remove month',
  undoFailed: (reason: string) => `Undo failed: ${reason}`,
  undo: 'Undo',
  notInMonth: 'It is not in any month yet',
  chooseMonth: 'Choose month',
};
