import type { ReactNode } from 'react';
import { plural } from '../plural';

// The texts of the Months screen.
const cycles = (count: number) => plural('en', count, { one: `${count} cycles`, other: `${count} cycles` });

export const monthsPage = {
  spent: 'Spent',
  plan: 'Plan',
  count: 'Count',
  income: 'Income',
  balance: 'Balance',
  averages: 'Averages',
  cycles,
  range: (count: number, first: string, last: string) => `${cycles(count)} · ${first} – ${last}`,
  daysLeftColumn: 'Days left',
  cycleColumn: 'Cycle',
  open: 'Open',
  notStarted: 'Not started',
  closed: 'Closed',
  // the words are in their own tag
  daysLeft: (count: number, unit: (words: string) => ReactNode) => (
    <>
      {count}
      {unit(plural('en', count, { one: ' days left', other: ' days left' }))}
    </>
  ),
  overview: 'Overview',
  overviewTable: 'Overview table',
  history: 'History',
  historyValue: 'History value',
  historyTable: 'History table',
};
