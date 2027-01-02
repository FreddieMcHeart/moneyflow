// The texts of the Plan screen.
const NO_SUB = 'No subcategory';
const sub = (name: string | null) => name ?? NO_SUB;

export const plan = {
  openCycle: 'Open This cycle',
  noSubcategory: NO_SUB,
  saveFailed: 'Save failed',
  // currency is null when the month has two lines
  notChanged: (skipped: { month: string; currency: string | null }[]) =>
    skipped.length
      ? `Not changed: ${skipped.map((k) => `${k.month} (plan in ${k.currency ?? 'two lines'})`).join(', ')}`
      : null,
  editName: (subcategory: string | null, month: string) => `Edit ${sub(subcategory)}, ${month}`,
  amountDialog: (subcategory: string | null, month: string) => `Plan amount for ${sub(subcategory)}, ${month}`,
  amountField: (subcategory: string | null, month: string) => `Amount for ${sub(subcategory)}, ${month}`,
  changeLess: (amount: string, month: string) => `${amount} less than ${month}`,
  changeMore: (amount: string, month: string) => `${amount} more than ${month}`,
  noDay: 'No day',
  day: 'Day',
  dayChip: (day: number) => `day ${day}`,
  dueDayName: (subcategory: string | null, day: number | null) =>
    day === null ? `Due day for ${sub(subcategory)}: not set` : `Due day for ${sub(subcategory)}: day ${day}`,
  dueDayLabel: (category: string, subcategory: string | null) => `Due day, ${category} · ${sub(subcategory)}`,
  dueDay: 'Due day',
  fromMonth: 'From month',
  lastDayNote: 'Day 31 is the last day of a shorter month.',
  amountsStay: 'Plan amounts do not change.',
  payoutName: (source: string | null, month: string, date: string | null) =>
    date === null ? `Payout date for ${sub(source)}, ${month}: not set` : `Payout date for ${sub(source)}, ${month}: ${date}`,
  setDate: 'set date',
  payoutLabel: (source: string | null, month: string) => `Payout date, ${sub(source)}, ${month}`,
  thisMonthNamed: (month: string) => `This month (${month})`,
  monthBeforeNamed: (month: string) => `The month before (${month})`,
  payoutDate: 'Payout date',
  infoOnly: 'For information only: it opens no cycle and is not shown in Coming up.',
  removeDate: 'Remove the date',
  applyTo: 'Apply to months',
  onlyThisMonth: 'Only this month',
  everyMonth: 'Every month from this one',
  thisMonth: 'This month',
  fromThisMonth: 'From this month on',
  chooseCategory: 'Choose a category',
  chooseSource: 'Choose a source',
  source: 'Source',
  amount: 'Amount',
  addLine: 'Add a plan line',
  addIncome: 'Add income',
  leftAfterPlan: 'left after plan',
  noLinesTitle: 'No plan lines yet',
  noLines: 'Add what you expect to spend or get in a month.',
  planAhead: 'Plan ahead',
  usdRate: (day: string, rate: string) =>
    `USD lines are converted at the NBU rate of ${day}: ${rate} UAH. Amounts for months ahead are estimates.`,
  expectedIncome: 'Expected income',
  plannedSpending: 'Planned spending',
  totalPlanned: 'Total planned',
  noMonthTitle: 'A month comes first',
  noMonth: 'Plan lines belong to a month, and no month is open yet. This cycle shows what to do next.',
};
