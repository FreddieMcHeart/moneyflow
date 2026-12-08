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
  category_colours: Record<string, string>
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
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

const isMock = (): boolean => import.meta.env.VITE_MOCK === '1'

async function throwApiError(res: Response): Promise<never> {
  let detail = ''
  try {
    const body = (await res.json()) as { detail?: unknown }
    if (typeof body?.detail === 'string') detail = body.detail
  } catch {
    // body is not JSON
  }
  throw new ApiError(res.status, detail || res.statusText || `HTTP ${res.status}`)
}

async function request<T>(path: string, params: Record<string, string | undefined>): Promise<T> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) query.set(key, value)
  }
  const qs = query.toString()
  const res = await fetch(qs ? `${path}?${qs}` : path)
  if (!res.ok) return throwApiError(res)
  return (await res.json()) as T
}

const mockColours = new Map<string, string>()

export function resetMockColours(): void {
  mockColours.clear()
}

export async function putCategoryColour(name: string, colour: string, token: string): Promise<{ category: string; colour: string }> {
  if (isMock()) {
    mockColours.set(name, colour)
    return { category: name, colour }
  }
  const res = await fetch(`/api/categories/${encodeURIComponent(name)}/colour`, {
    method: 'PUT',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
    body: JSON.stringify({ colour }),
  })
  if (!res.ok) return throwApiError(res)
  return (await res.json()) as { category: string; colour: string }
}

// MF-18/T3 RED stubs: the bodies do nothing yet.
export async function addCategory(name: string, token: string): Promise<{ category: string }> {
  void name
  void token
  return undefined as never
}

export async function renameCategory(name: string, newName: string, token: string): Promise<{ category: string }> {
  void name
  void newName
  void token
  return undefined as never
}

export async function removeCategory(name: string, token: string): Promise<{ removed: string }> {
  void name
  void token
  return undefined as never
}

export async function addSubcategory(category: string, name: string, token: string): Promise<{ category: string; subcategory: string }> {
  void category
  void name
  void token
  return undefined as never
}

export async function renameSubcategory(
  category: string,
  subcategory: string,
  newName: string,
  token: string,
): Promise<{ category: string; subcategory: string }> {
  void category
  void subcategory
  void newName
  void token
  return undefined as never
}

export async function removeSubcategory(category: string, subcategory: string, token: string): Promise<{ removed: string }> {
  void category
  void subcategory
  void token
  return undefined as never
}

export function resetMockCategories(): void {
  // stub
}

export async function getMeta(): Promise<Meta> {
  if (isMock()) {
    const base = (await import('./mocks/meta.json')).default as unknown as Meta
    return { ...base, category_colours: { ...base.category_colours, ...Object.fromEntries(mockColours) } }
  }
  return request<Meta>('/api/meta', {})
}

export async function getCycle(month: string | undefined, currency: Currency): Promise<CycleScreen> {
  if (isMock()) {
    const mod =
      currency === 'USD'
        ? await import('./mocks/cycle.USD.json')
        : currency === 'ALL'
          ? await import('./mocks/cycle.ALL.json')
          : await import('./mocks/cycle.json')
    return mod.default as unknown as CycleScreen
  }
  return request<CycleScreen>('/api/cycle', { month, currency })
}

export interface MonthsAverages {
  income: Money
  plan: Money
  spent: Money
  balance: Money
  cycles_counted: number
}

export interface OverviewRow {
  month: string
  open: boolean
  income: Money
  plan: Money
  spent: Money
  balance: Money
  days_left: number | null
}

export interface HistoryCell {
  month: string
  spent: Money
  plan: Money
  count: number
}

export interface HistoryRow {
  category: string
  cells: HistoryCell[]
}

export interface MonthsScreen {
  averages: MonthsAverages
  overview: OverviewRow[]
  history: { months: string[]; rows: HistoryRow[] }
}

export interface TxGroup {
  category: string | null
  subcategory: string | null
  count: number
  total: Money
  rows: TxRow[]
}

export interface TransactionsScreen {
  month: string
  to_review: TxRow[]
  groups: TxGroup[]
}

export async function getMonths(currency: Currency): Promise<MonthsScreen> {
  if (isMock()) {
    const mod =
      currency === 'USD'
        ? await import('./mocks/months.USD.json')
        : currency === 'ALL'
          ? await import('./mocks/months.ALL.json')
          : await import('./mocks/months.json')
    return mod.default as unknown as MonthsScreen
  }
  return request<MonthsScreen>('/api/months', { currency })
}

export async function getTransactions(q: {
  month: string
  category?: string
  text?: string
  currency: Currency
}): Promise<TransactionsScreen> {
  if (isMock()) {
    const mod =
      q.currency === 'USD'
        ? await import('./mocks/transactions.USD.json')
        : q.currency === 'ALL'
          ? await import('./mocks/transactions.ALL.json')
          : await import('./mocks/transactions.json')
    return mod.default as unknown as TransactionsScreen
  }
  return request<TransactionsScreen>('/api/transactions', {
    month: q.month,
    currency: q.currency,
    category: q.category,
    text: q.text === '' ? undefined : q.text,
  })
}

export interface PlanCell {
  month: string
  amount: Money
  currency?: string | null
  native?: string | null
}

export interface PlanSub {
  subcategory: string | null
  cells: PlanCell[]
}

export interface PlanCategory {
  category: string
  cells: PlanCell[]
  subcategories: PlanSub[]
}

export interface PlanRate {
  day: string
  rate: string
}

export interface PlanScreen {
  months: string[]
  categories: PlanCategory[]
  total: PlanCell[]
  rate?: PlanRate | null
  open_month: string | null
}

export interface CatEntry {
  category: string
  subcategories: (string | null)[]
}

export interface CategoriesScreen {
  categories: CatEntry[]
}

export async function getPlan(currency: Currency): Promise<PlanScreen> {
  if (isMock()) {
    const mod =
      currency === 'USD'
        ? await import('./mocks/plan.USD.json')
        : currency === 'ALL'
          ? await import('./mocks/plan.ALL.json')
          : await import('./mocks/plan.json')
    const plan = structuredClone(mod.default) as unknown as PlanScreen
    for (const line of mockPlanEdits) applyMockPlanEdit(plan, line)
    return plan
  }
  return request<PlanScreen>('/api/plan', { currency })
}

export async function getCategories(): Promise<CategoriesScreen> {
  if (isMock()) {
    const mod = await import('./mocks/categories.json')
    return mod.default as unknown as CategoriesScreen
  }
  return request<CategoriesScreen>('/api/categories', {})
}

export interface PlanLine {
  month: string
  category: string
  subcategory: string
  currency: string
  amount: string
}

let mockPlanEdits: PlanLine[] = []

export function resetMockPlan(): void {
  mockPlanEdits = []
}

const addAmount = (cell: PlanCell | undefined, diff: number): void => {
  if (cell) cell.amount = (Number(cell.amount) + diff).toFixed(2)
}

// Mock only: no currency conversion. The new amount is written to native and amount alike,
// and the difference goes to that month's category and Total cells.
function applyMockPlanEdit(plan: PlanScreen, line: PlanLine): void {
  const cat = plan.categories.find((c) => c.category === line.category)
  const sub = cat?.subcategories.find((s) => (s.subcategory ?? '') === line.subcategory)
  const cell = sub?.cells.find((x) => x.month === line.month)
  if (!cat || !cell) return
  const diff = Number(line.amount) - Number(cell.amount)
  cell.native = line.amount
  cell.amount = line.amount
  addAmount(cat.cells.find((x) => x.month === line.month), diff)
  addAmount(plan.total.find((x) => x.month === line.month), diff)
}

export async function putPlanAmount(line: PlanLine, token: string): Promise<PlanLine> {
  if (isMock()) {
    mockPlanEdits.push({ ...line })
    return { ...line }
  }
  const res = await fetch('/api/plan', {
    method: 'PUT',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
    body: JSON.stringify(line),
  })
  if (!res.ok) return throwApiError(res)
  return (await res.json()) as PlanLine
}
