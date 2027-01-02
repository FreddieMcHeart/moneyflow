import type { ReactNode } from 'react';

type Shown = (words: string) => ReactNode;

export const cash = {
  title: 'Cash',
  kinds: { spending: 'Spending', income: 'Income', correction: 'Correction' },
  notes: {
    spending: "Counts as spending in this cycle's budget",
    income: "Counts as income in this cycle's budget",
    correction: 'Changes cash and the total, not the budget',
  },
  cashAndTotalOnly: 'Cash and total only',
  income: 'Income',
  cashIsNow: (amount: string) => `Cash is now ${amount}. Check the difference and save again`,
  badAmount: 'Enter an amount of 0 or more, at most 2 decimals',
  iHaveNow: (currency: string) => `I have now, ${currency}`,
  same: 'The same as the app has',
  less: (amount: string) => `${amount} less than the app has. What was it?`,
  more: (amount: string) => `${amount} more than the app has. What was it?`,
  whatWasIt: 'What was it',
  noSubcategory: 'No subcategory',
  undoFailed: 'Undo failed, try again',
  inHand: 'Cash in hand',
  editInHand: 'Edit cash in hand',
  pastFailed: "Past edits didn't load",
  pastEdits: 'Past edits',
  undo: 'Undo',
  undoTitle: 'Undo cash edit',
  // the difference is in its own tag
  undoLine: {
    spending: (day: string, difference: string, amount: Shown) => (
      <>
        {day}: spending, {amount(difference)}
      </>
    ),
    income: (day: string, difference: string, amount: Shown) => (
      <>
        {day}: income, {amount(difference)}
      </>
    ),
    correction: (day: string, difference: string, amount: Shown) => (
      <>
        {day}: correction, {amount(difference)}
      </>
    ),
  },
  saved: {
    spending: (amount: string) => `Cash saved, ${amount} spending`,
    income: (amount: string) => `Cash saved, ${amount} income`,
    correction: (amount: string) => `Cash saved, ${amount} correction`,
  },
};
