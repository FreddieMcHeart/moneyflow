import { plural } from '../plural';

// The Transactions screen and the editor of one transaction.
export const transactions = {
  date: 'Date',
  description: 'Description',
  account: 'Account',
  amount: 'Amount',
  mcc: 'MCC',
  undo: 'Undo',
  edited: 'Edited',
  editCategory: 'Edit category',
  editMonth: 'Edit month',
  uncategorised: 'Uncategorised',
  undoFailed: 'Undo failed, try again',
  headline: (month: string, count: number) =>
    `${month} · ${count} ${plural('en', count, { one: 'transaction', other: 'transactions' })}`,
  toReview: 'To review',
  toReviewTable: 'To review table',
  groupTable: (category: string | null, subcategory: string | null) =>
    `${category ?? 'Uncategorised'}${subcategory === null ? '' : `, ${subcategory}`} table`,
  notCounted: 'Not counted',
  notCountedTable: 'Not counted table',
  categorySaved: 'Category saved',
  noMonth: 'No month',
  budgetMonthFrom: (month: string, start: string) => `${month}, from ${start}`,
  history: 'Change history',
  noChanges: 'No changes yet. The category comes from the rules.',
  notCountedNote: (note: string) => `Not counted: ${note}`,
  countedAgain: 'Counted again',
  saveFailed: 'Save failed',
  salaryFor: (monthAndYear: string) => `Salary for ${monthAndYear}`,
  countsFrom: (day: string, theDayItCame: boolean) => `Counts from ${day}${theDayItCame ? ', the day it came' : ''}`,
  changeMonth: 'Change month',
  dontCountTitle: "Don't count this transaction",
  changeCategory: 'Change category',
  leavesTotals: 'It leaves its group and every total. You can undo it.',
  dontCount: "Don't count",
};
