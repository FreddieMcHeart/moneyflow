import type { ReactNode } from 'react';
import { accounts } from './en/accounts';
import { cash } from './en/cash';
import { categories } from './en/categories';
import { cycle } from './en/cycle';
import { monthsPage } from './en/monthsPage';
import { people } from './en/people';
import { plan } from './en/plan';
import { salary } from './en/salary';
import { transactions } from './en/transactions';
import { plural } from './plural';

const MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// The English texts, grouped by screen or part. Whole sentences only: a text with values is a function.
export const en = {
  app: {
    logo: 'MF',
    name: 'MoneyFlow',
    version: (version: string) => `Version ${version}`,
  },
  common: {
    quoted: (words: string) => `“${words}”`,
    cancel: 'Cancel',
    save: 'Save',
    search: 'Search',
    dataTable: 'Data table',
    month: 'Month',
  },
  dates: {
    months: MONTHS_SHORT,
    // month is 1 to 12
    dayMonth: (day: number, month: number) => `${day} ${MONTHS_SHORT[month - 1] ?? ''}`,
    today: 'today',
    yesterday: 'yesterday',
    dayAndTime: (day: string, time: string) => `${day}, ${time}`,
  },
  queryState: {
    loading: 'Loading…',
    failed: 'Something went wrong',
    retry: 'Retry',
    empty: 'Nothing here yet',
  },
  nav: {
    cycle: 'This cycle',
    months: 'Months',
    transactions: 'Transactions',
    plan: 'Plan',
    categories: 'Categories',
    accounts: 'Accounts',
    people: 'People',
    main: 'Main',
    tabs: 'Tabs',
    toReview: (count: number) => `${count} to review`,
    waiting: (count: number) => `${count} waiting`,
    // the count and its words are in two tags
    waitingBadge: (count: number, shown: (count: number) => ReactNode, spoken: (words: string) => ReactNode) => (
      <>
        {shown(count)}
        {spoken(' waiting')}
      </>
    ),
  },
  sidebar: {
    expand: 'Expand sidebar',
    collapse: 'Collapse sidebar',
    collapseShort: 'Collapse',
    resize: 'Resize sidebar',
    // the word is hidden when the sidebar is collapsed
    version: (version: string, word: (word: string) => ReactNode) => (
      <>
        {word('Version ')}
        {version}
      </>
    ),
  },
  theme: {
    light: 'Light theme',
    dark: 'Dark theme',
  },
  currency: {
    label: 'Currency',
    UAH: '₴ UAH',
    USD: '$ USD',
    ALL: 'All',
  },
  notLive: {
    title: 'Copy, read only',
    note: 'Changes are off.',
    open: 'Open the live app',
  },
  accountKinds: {
    bank: 'Bank accounts',
    cash: 'Cash',
    investment: 'Investments',
    debt: 'Owed to me',
  },
  accountPicker: {
    chooseLabel: 'Choose accounts for the sidebar',
    choose: 'Choose',
    title: 'Shown in the sidebar',
    bigNumber: 'Big number',
    total: 'Total',
    peopleWhoOweMe: 'People who owe me',
    note: "Ticks don't change the big number",
  },
  balances: {
    total: 'Total',
    withLimit: '+ limit',
    old: 'old',
    none: 'No balance',
    failed: "Balances didn't load",
    failedLabel: "Accounts, balances didn't load",
    notCounted: (count: number) => `${count} not counted`,
    withoutDebts: 'without debts',
    linkLabel: (label: string, sum: string, withoutDebts: boolean, notCounted: number) =>
      `Accounts, ${label.toLowerCase()} ${sum}${withoutDebts ? ' without debts' : ''}${notCounted ? `, ${notCounted} not counted` : ''}`,
    more: (count: number, old: number) => `+${count} more${old ? `, ${old} old` : ''}`,
  },
  signIn: {
    waitingTitle: 'Waiting for the sign-in',
    endedTitle: 'Your session ended',
    finishInTab: 'Finish it in the new tab.',
    signInToGoOn: 'Sign in with Google to go on.',
    goesOnByItself: 'This page goes on by itself.',
    stillHere: 'What you typed on this page is still here.',
    notSaved: 'Your last change was not saved.',
    saveAgain: 'Save it again after you sign in.',
    openTabAgain: 'Open the tab again',
    signIn: 'Sign in',
    noRoleTitle: "You don't have a role yet",
    signedInAs: (email: string) => `You signed in as ${email}.`,
    ownerGivesRole: 'An owner of MoneyFlow has to give you a role.',
    thenTryAgain: 'After that, press Try again.',
    useAnotherAccount: 'Use another account',
    tryAgain: 'Try again',
    noAccessTitle: 'This account has no access',
    noAccess: "This Google account can't open MoneyFlow.",
    askOwner: 'If you need access, ask an owner.',
  },
  bank: {
    label: 'Bank load',
    doing: {
      statement: 'Waiting for the bank, it answers once a minute',
      balances: 'Reading the balances',
      save: 'Saving the new transactions',
    },
    errors: {
      bank_down: 'The bank did not answer',
      row_refused: 'MoneyFlow could not save the new transactions',
      stopped: 'The load stopped halfway',
      not_started: 'The load could not be started',
      database: 'The database did not answer',
      other: 'Something went wrong',
    },
    tokenRefused: (person: string | null | undefined) => `The bank did not accept the key${person ? ` of ${person}` : ''}`,
    alreadyGoing: (byHand: boolean, time: string | null) =>
      `A load is already going, ${byHand ? 'it was started by hand' : 'the schedule started it'}${time ? ` at ${time}` : ''}`,
    never: 'The bank has not been loaded yet',
    loaded: (when: string) => `Bank loaded ${when}`,
    loadedJustNowShort: (added: number) => `Loaded just now, ${added || 'no'} new`,
    loadedJustNow: (added: number) =>
      plural('en', added, {
        one: `Bank loaded just now, ${added} new transaction`,
        other: `Bank loaded just now, ${added || 'no'} new transactions`,
      }),
    hasMore: 'The bank has more to load',
    step: (step: number, of: number) => `Step ${step} of ${of}`,
    starting: 'Starting the load',
    minutesLeft: (minutes: number) =>
      plural('en', minutes, { one: `about ${minutes} minute left`, other: `about ${minutes} minutes left` }),
    countedAsSpending: 'It was counted as spending',
    countedIn: (category: string, subcategory: string | null | undefined) =>
      `It was counted in ${category}${subcategory ? `, ${subcategory}` : ''}`,
    isTransfer: (sum: string, day: string) => `${sum} on ${day} is a transfer now`,
    isTransferSecondSide: (sum: string, day: string) => `${sum} on ${day} is a transfer now, its second side came`,
    secondSideCame: (counted: string) => `Its second side came. ${counted}`,
    heldRow: (sum: string, day: string, account: string) => `${sum} on ${day}, ${account}`,
    ok: 'OK',
    unchanged: 'Your data has not changed. ',
    lastGood: (when: string) => `Last good load: ${when}`,
    balancesNotUpdated: 'Balances were not updated',
    notLoaded: (count: number) =>
      plural('en', count, { one: `${count} transaction is not loaded`, other: `${count} transactions are not loaded` }),
    startFailed: 'The load could not be started',
    tryAgain: 'Try again',
    loadNow: 'Load now',
  },
  held: {
    spending: "It's spending",
    dontCount: "Don't count",
    notCountedTitle: "Don't count this transaction",
    notWaiting: 'Not saved, this transaction is not waiting any more',
    loadGoing: 'Not saved, a load is going. Try again when it ends',
    notSavedBecause: (reason: string) => `Not saved. ${reason}`,
    notSavedTryAgain: 'Not saved, try again',
    couldNotSave: 'Could not be saved, try again',
    savedSpending: (sum: string, category: string, subcategory: string) =>
      `Saved: ${sum} in ${category}${subcategory ? `, ${subcategory}` : ''}`,
    savedNotCounted: (sum: string) => `Saved: ${sum}, not counted`,
    staysOut: 'It is saved, but it stays out of every total.',
  },
  heldReasons: {
    no_second_side: 'A transfer with no second side',
    waits_for_rows: "A transfer, waiting for new rows on the other person's card",
    second_side_late: 'Its second side came after it was counted as spending',
    sides_differ: 'Its two sides do not match',
    not_in_a_month: 'Its day is outside every month',
    debt_over: 'It pays back more than is owed',
    other: 'MoneyFlow could not place it',
  },
  txFields: {
    category: 'Category',
    allCategories: 'All categories',
    choose: 'Choose…',
    subcategory: 'Subcategory',
    none: 'none',
    reason: 'Reason',
    reasonExample: 'For example: paid for a friend',
  },
  accounts,
  cash,
  categories,
  cycle,
  monthsPage,
  people,
  plan,
  salary,
  transactions,
};
