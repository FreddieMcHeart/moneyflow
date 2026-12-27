// Why a row of a bank load is not loaded, in words. The server sends the code.
const REASONS: Record<string, string> = {
  no_second_side: 'A transfer with no second side',
  waits_for_rows: "A transfer, waiting for new rows on the other person's card",
  second_side_late: 'Its second side came after it was counted as spending',
  sides_differ: 'Its two sides do not match',
  not_in_a_month: 'Its day is outside every month',
  debt_over: 'It pays back more than is owed',
  other: 'MoneyFlow could not place it',
};

export const heldReason = (code: string): string => REASONS[code] ?? REASONS.other;
