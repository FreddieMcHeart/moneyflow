export type Money = string
export type Currency = 'UAH' | 'USD' | 'ALL'
export type State = 'unplanned' | 'over' | 'near' | 'ok'

export interface TxRow {
  transaction_id: string
  part: number
  date: string
  description: string
  account: string
  category: string | null
  subcategory: string | null
  amount: Money
  currency: string
  amount_uah: Money | null
  mcc: string | null
}

export interface Meta {
  months: string[]
  open_month: string | null
  categories: string[]
  to_review_count: number
  today: string
}

export interface Headline {
  month: string
  start: string
  end: string | null
  open: boolean
  day: number | null
  days_total: number | null
  days_left: number | null
}

export interface Stats {
  income: Money
  income_count: number
  plan: Money
  plan_categories: number
  spent: Money
  spent_pct_of_plan: number | null
  left: Money
  per_day_left: Money | null
}

export interface SubLine {
  subcategory: string | null
  plan: Money
  spent: Money
  left: Money
  state: State
  count: number
}

export interface CategoryLine {
  category: string
  plan: Money
  spent: Money
  left: Money
  state: State
  count: number
  subcategories: SubLine[]
}

export interface PieSlice {
  label: string
  spent: Money
  share_pct: number
}

export interface ComingUp {
  category: string
  subcategory: string | null
  plan: Money
  spent: Money
  left: Money
}

export interface CycleScreen {
  headline: Headline
  stats: Stats
  categories: CategoryLine[]
  pie: PieSlice[]
  coming_up: ComingUp[]
  to_review: TxRow[]
}

export class ApiError extends Error {
  status = 0
  detail = ''
}

export function getMeta(): Promise<Meta> {
  throw new Error('not implemented')
}

export function getCycle(month: string | undefined, currency: Currency): Promise<CycleScreen> {
  void month
  void currency
  throw new Error('not implemented')
}
