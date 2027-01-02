import { MONTHS_LONG } from './monthNames';
import type { ReactNode } from 'react';
import { plural } from '../plural';

export const cycle = {
  noMonthForSalary: 'Give your salary a month',
  noMonthForSalaryLine: 'No month is open yet. It opens when you choose the month of the salary above.',
  notStarted: 'Your first month has not started',
  notStartedLine: 'This page fills in when it does. You can load bank rows and sort them now.',
  loadRows: 'Load your bank rows',
  loadRowsLine: 'No month is open yet. The first salary on an income account opens one.',
  loadRowsReadme: 'The README says how to load a CSV file from your bank.',

  // "YYYY-MM"
  title: (month: string) => `${MONTHS_LONG[Number(month.split('-')[1]) - 1] ?? month} cycle`,
  from: (day: string) => `from ${day}`,
  dayOf: (day: number, total: number) => `day ${day} of ${total}`,

  income: 'Income',
  planned: 'Planned',
  spent: 'Spent',
  leftInPlan: 'Left in plan',
  deposits: (count: number) => plural('en', count, { one: `${count} deposit`, other: `${count} deposits` }),
  depositsSoFar: (count: number) => plural('en', count, { one: `${count} deposit so far`, other: `${count} deposits so far` }),
  // English says "1 categories" today
  categories: (count: number) => plural('en', count, { one: `${count} categories`, other: `${count} categories` }),
  acrossCategories: (count: number) =>
    plural('en', count, { one: `across ${count} categories`, other: `across ${count} categories` }),
  pctOfPlan: (pct: number) => `${pct}% of plan`,
  daysToGo: (count: number) => plural('en', count, { one: `${count} days to go`, other: `${count} days to go` }),
  // the amount is in its own tag
  aDay: (amount: string, shown: (amount: string) => ReactNode) => (
    <>
      {shown(amount)} a day
    </>
  ),

  closed: 'closed',
  noSpendingYet: 'no spending yet',
  unplanned: 'unplanned',
  over: (amount: string) => `over ${amount}`,
  paid: 'paid',
  left: (amount: string) => `${amount} left`,

  close: 'Close',
  undo: 'Undo',
  closeLabel: (name: string) => `Close ${name}`,
  undoLabel: (name: string) => `Undo ${name}`,
  otherLine: 'Other',
  tx: (count: number) => plural('en', count, { one: `${count} tx`, other: `${count} tx` }),

  planVsActual: 'Plan vs actual',
  byCategory: 'By category',
  noCategories: 'No categories yet',
  showMore: (count: number) =>
    plural('en', count, { one: `Show ${count} more categories`, other: `Show ${count} more categories` }),
  whereTheMoneyWent: 'Where the money went',
  nothingSpent: 'Nothing spent yet',
  donutLabel: 'Spending share donut chart',
  donutSpent: 'spent',
  comingUp: 'Coming up',
  toPay: (amount: string) => `${amount} to pay`,
  toReview: 'To review',
  viewAll: 'View all',
  nothingToReview: 'Nothing to review',
  everyCategorised: 'Every transaction this cycle has a category.',
  mcc: (code: string) => `MCC ${code}`,
  mccNone: 'MCC none',

  daysLate: (count: number) => plural('en', count, { one: `${count} day late`, other: `${count} days late` }),
  inDays: (count: number) => plural('en', count, { one: `in ${count} day`, other: `in ${count} days` }),
  cycleNotStarted: 'This cycle has not started yet.',
  cycleClosed: 'This cycle is closed.',
  noDueDays: 'No payment has a due day yet.',
  nothingInCurrency: 'Nothing to pay in this currency.',
  everyPaymentMade: 'Every payment with a due day is made or closed.',
  setDueDays: 'Set due days on Plan',
  bankDataUpTo: (day: string) => `Bank data up to ${day}. A payment made later is not here yet.`,

  closeFailed: 'Close failed, try again',
  undoFailed: 'Undo failed, try again',
  retry: 'Retry',
  isClosed: (name: string) => `${name} is closed`,
};
