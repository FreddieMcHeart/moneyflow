// Made-up data only (the repository is public). Hard on purpose: long names, one unbroken word, big amounts.
import type {
  AccountRow, AccountsScreen, BankLoad, CashEdit, CategoriesScreen, CycleScreen, Meta, MonthsScreen,
  Person, PlanScreen, Salary, TransactionsScreen, TransferRow, TxRow,
} from '../src/api';

const WORD = 'Supercalifragilisticexpialidocious' + 'abcdef'; // 40 characters, no break
const LONG_LATIN = 'Imaginary Lantern Emporium and Northern Cloudberry Workshop, order 0000 of nothing';
const LONG_CYR = 'Вигадана крамниця повітряних кульок та паперових корабликів біля неіснуючого озера';
const LONG_ACCOUNT = 'Imaginary Everyday Spending Card Blue';
const LONG_ACCOUNT_CYR = 'Вигадана скарбничка на чорний день у валюті';
const LONG_OWNER = 'Bartholomew Featherstonehaugh-Wigglesworth';
const CATEGORY = 'Household odds, ends and other made-up necessities';
const SUB = 'Replacement parts for imaginary contraptions';
const PEOPLE = 'Debts';
const BIG = '-1234567.89';
const MONTHS = ['2030-01', '2030-02', '2030-03', '2030-04', '2030-05', '2030-06'];
const MONTH = '2030-01';

let n = 0;
function tx(over: Partial<TxRow>): TxRow {
  n += 1;
  return {
    transaction_id: 'mock-' + n, part: 0, date: '2030-01-' + String((n % 27) + 1).padStart(2, '0'),
    description: 'Tea', account: LONG_ACCOUNT, category: CATEGORY, subcategory: SUB, amount: BIG, currency: 'UAH',
    amount_uah: BIG, mcc: '5999', editable: true, ruled: false, salary: false, ...over,
  };
}

const hardRows = (category: string | null, subcategory: string | null): TxRow[] =>
  [
    { description: LONG_LATIN },
    { description: LONG_CYR, account: LONG_ACCOUNT_CYR, mcc: null },
    { description: WORD },
    { description: LONG_LATIN, ruled: true },
    { description: LONG_CYR, ruled: true, currency: 'USD', amount: BIG, amount_uah: '-51234567.89', mcc: null },
    { description: WORD, ruled: true, account: LONG_ACCOUNT_CYR },
    { description: 'Tea', ruled: true },
    { description: 'Bun', account: 'Cash', amount: '-5.00', amount_uah: '-5.00', editable: false },
  ].map((r) => tx({ category, subcategory, ...r }));

export const transactions: TransactionsScreen = {
  month: MONTH,
  to_review: hardRows(null, null),
  groups: [
    { category: CATEGORY, subcategory: SUB, count: 8, total: '-12345678.90', rows: hardRows(CATEGORY, SUB) },
    { category: 'Food', subcategory: null, count: 8, total: BIG, rows: hardRows('Food', null) },
  ],
  not_counted: [LONG_LATIN, LONG_CYR, WORD, 'Tea'].map((description, i) => ({
    transaction_id: 'left-out-' + i, date: '2030-01-05', description, account: i % 2 ? LONG_ACCOUNT_CYR : LONG_ACCOUNT,
    amount: BIG, currency: i % 2 ? 'USD' : 'UAH', note: i === 2 ? WORD : 'Paid back by a made-up neighbour the same afternoon',
  })),
};

const categoryNames = [CATEGORY, 'Food', WORD, 'Неймовірно довга назва вигаданої категорії витрат', PEOPLE, 'Fun', 'Pets', 'Travel'];

const OWNER = 'Imaginary.lantern.keeper.with.a.very.long.address@cloudberry-workshop.example.com';

export const people: Person[] = [
  { email: WORD + '@example.com', role: 'waiting', listed: true, you: false },
  { email: OWNER, role: 'owner', listed: true, you: true },
  { email: 'sam@example.com', role: 'editor', listed: true, you: false },
  { email: 'chris@example.com', role: 'editor', listed: false, you: false },
];

export const meta: Meta = {
  me: { email: OWNER, role: 'owner', people: true },
  months: [MONTH, '2029-12'], open_month: MONTH, categories: categoryNames, to_review_count: 128, today: '2030-01-15', version: '0.100.0',
  category_colours: Object.fromEntries(categoryNames.map((c, i) => [c, ['#2563eb', '#16a34a', '#d97706', '#9333ea'][i % 4]!])),
  months_by: 'salary',
  waiting_salaries: [{ transaction_id: 'salary-1', date: '2030-01-14', amount: '1234567.89', currency: 'USD', amount_uah: '51234567.89', description: LONG_LATIN }],
};

export const salary: Salary = { ...meta.waiting_salaries[0]!, month: null, start: null, months: MONTHS, suggested_month: '2030-02' };

export const categories: CategoriesScreen = {
  categories: categoryNames.map((category, i) => ({
    category,
    subcategories: i === 6 ? [] : [SUB, WORD, 'Дуже довга вигадана підкатегорія для перевірки перенесення', 'Short', null],
  })),
};

const account = (id: string, over: Partial<AccountRow>): AccountRow => ({
  id, name: LONG_ACCOUNT, kind: 'bank', owner: LONG_OWNER, currency: 'UAH', balance: '1234567.89', balance_uah: '1234567.89',
  available: '2345678.90', read_at: '2030-01-15T05:00:00Z', stale: false, ...over,
});

export const accounts: AccountsScreen = {
  total: {
    amount: '123456789.01', currency: 'UAH', rates: [{ currency: 'USD', rate: '41.2345', date: '2030-01-15' }],
    by_kind: [{ kind: 'bank', amount: '98765432.10' }, { kind: 'cash', amount: BIG }, { kind: 'investment', amount: '1234567.89' }, { kind: 'debt', amount: '1234567.89' }],
    left_out: [LONG_ACCOUNT_CYR],
  },
  accounts: [
    account('a1', { stale: true }),
    account('a2', { name: LONG_ACCOUNT_CYR, currency: 'USD', balance: BIG, balance_uah: '-51234567.89' }),
    account('a3', { name: WORD, balance: null, balance_uah: null, available: null, read_at: null }),
    account('c1', { kind: 'cash', name: 'Cash in the imaginary biscuit tin', stale: true }),
    account('c2', { kind: 'cash', name: 'Cash, dollars under the made-up mattress', currency: 'USD' }),
    account('i1', { kind: 'investment', name: 'Imaginary Lighthouse Savings Certificate', investment: { opening: '1234567.89', contributed: '1234567.89', withdrawn: '2345678.90', over_withdrawn: '1234567.89' } }),
    account('d1', { kind: 'debt', name: 'Wilhelmina Thistlewood-Pumpernickel owes me' }),
  ],
};

export const transfers: TransferRow[] = [0, 1, 2].map((i) => ({
  id: 't' + i, date: '2030-01-1' + i, from_account: 'a1', to_account: 'c1', from_name: i ? LONG_ACCOUNT_CYR : LONG_ACCOUNT, to_name: 'Cash in the imaginary biscuit tin',
  amount: '1234567.89', currency: i === 1 ? 'USD' : 'UAH', note: [LONG_LATIN, WORD, null][i] ?? null, created_at: '2030-01-10T10:00:00',
  same_as_bank_row: i === 2 ? 'mock-1' : null,
}));

export const cashEdits: CashEdit[] = (['spending', 'income', 'correction'] as const).map((kind, i) => ({
  id: 'e' + i, date: '2030-01-1' + i, kind, difference: i === 1 ? '1234567.89' : BIG, counted: '1234567.89',
  category: kind === 'correction' ? null : CATEGORY, subcategory: kind === 'correction' ? null : SUB, created_at: '2030-01-1' + i + 'T10:00:00',
}));

const line = (subcategory: string | null, state: 'unplanned' | 'over' | 'near' | 'ok', over: { count?: number; closed?: boolean } = {}) => ({
  subcategory, plan: state === 'unplanned' ? '0.00' : '1234567.89', spent: state === 'over' ? '2345678.90' : '1000000.01',
  left: state === 'over' ? '-1111111.01' : '234567.88', state, count: 128, closed: false, ...over,
});

export const cycle: CycleScreen = {
  headline: { month: MONTH, start: '2029-12-25', end: '2030-01-24', open: true, day: 22, days_total: 31, days_left: 9 },
  stats: { income: '12345678.90', income_count: 12, plan: '11234567.89', plan_categories: 18, spent: '9876543.21', spent_pct_of_plan: 188, left: BIG, per_day_left: '123456.78' },
  categories: categoryNames.map((category) => ({
    category, plan: '12345678.90', spent: '13456789.01', left: '-1111110.11', state: 'over', count: 1234,
    subcategories: [line(SUB, 'over'), line(WORD, 'ok'), line('Дуже довга вигадана підкатегорія для перевірки перенесення', 'unplanned'), line('Short', 'ok', { count: 0 }), line('Closed one', 'near', { closed: true })],
  })),
  pie: [{ label: CATEGORY, spent: '5000000.00', share_pct: 45 }, { label: WORD, spent: '3000000.00', share_pct: 30 }, { label: 'Other', spent: '1876543.21', share_pct: 25 }],
  coming_up: [CATEGORY, WORD, 'Food'].map((category, i) => ({ category, subcategory: i === 2 ? null : SUB, plan: '1234567.89', spent: '0.00', left: '1234567.89', due: '2030-01-2' + i, days: [-3, 0, 12][i]! })),
  due_left: '3703703.67', due_set: true, bank_to: '2030-01-15', to_review: hardRows(null, null),
};

export const bankLoad: BankLoad = {
  can_load: true, state: 'done', run: 'r-1', by: 'schedule', started_at: '2030-01-15T05:00:03Z', ended_at: '2030-01-15T05:03:12Z', last_ok_at: '2030-01-15T05:03:12Z',
  progress: null, result: { added: 1234, changed: 56, balances_ok: false, differences: 3 }, error: null,
  held: [LONG_LATIN, LONG_CYR, WORD].map((description, i) => ({ id: 'h' + i, description, day: '2030-01-12', amount: BIG, currency: i === 1 ? 'USD' : 'UAH', account: i ? LONG_ACCOUNT_CYR : LONG_ACCOUNT, reason: 'no_second_side', comment: '' })),
  answers_changed: [],
};

export const months: MonthsScreen = {
  averages: { income: '12345678.90', plan: '11234567.89', spent: '9876543.21', balance: BIG, cycles_counted: 5 },
  overview: [...MONTHS].reverse().map((month, i) => ({ month, open: i === 0, income: '12345678.90', plan: '11234567.89', spent: '13456789.01', balance: BIG, days_left: i === 0 ? 9 : null })),
  history: { months: MONTHS, rows: categoryNames.map((category) => ({ category, cells: MONTHS.map((month) => ({ month, spent: '1234567.89', plan: '1000000.00', count: 123 })) })) },
};

const cells = (currency = 'UAH') =>
  MONTHS.map((month, i) => ({ month, amount: '1234567.89', currency, native: '1234567.89', change: i % 2 ? '-1234567.89' : i ? '1234567.89' : null }));
const planSub = (subcategory: string | null, i: number) => ({ subcategory, cells: cells(i % 2 ? 'USD' : 'UAH').map((c) => ({ ...c, due_day: i % 2 ? 28 : null })) });

export const plan: PlanScreen = {
  months: MONTHS, open_month: MONTH, rate: { day: '2030-01-15', rate: '41.2345' },
  categories: categoryNames.slice(0, 4).map((category) => ({ category, cells: cells(), subcategories: [SUB, WORD, 'Дуже довга вигадана підкатегорія для перевірки перенесення'].map(planSub) })),
  total: cells(),
  income: ['Salary from the Imaginary Lantern Emporium', WORD].map((subcategory, i) => ({ subcategory, cells: cells(i ? 'USD' : 'UAH').map((c) => ({ ...c, due_day: 5, due_prev_month: false, payout_date: i ? null : c.month + '-05' })) })),
  income_total: cells(),
  left: MONTHS.map((month) => ({ month, amount: BIG, change: null })),
};
