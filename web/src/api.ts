/* eslint-disable no-restricted-syntax -- answers of the mock, names from the data and one text of the server that is compared, nothing this file writes on screen */
import { fromKopecks, toKopecks } from './format'
import { reportRefusal, waitingEmail } from './signIn'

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
  editable: boolean
  ruled: boolean
  salary: boolean
}

export interface WaitingSalary {
  transaction_id: string
  date: string
  amount: Money
  currency: string
  amount_uah: Money | null
  description: string
}

// `month` and `start` are null while the salary waits.
export interface Salary extends WaitingSalary {
  month: string | null
  start: string | null
  months: string[]
  suggested_month: string
}

export interface SalaryEffect {
  month: string
  start: string | null
  month_start: string | null
  start_changes: boolean
  previous: { month: string | null; end: string | null }
  moved: number
  counted_month: string | null
}

export interface SalaryMonthSnapshot {
  budget_month: string
  start: string
}

export interface Meta {
  months: string[]
  open_month: string | null
  categories: string[]
  to_review_count: number
  today: string
  category_colours: Record<string, string>
  waiting_salaries: WaitingSalary[]
  me?: { email: string; role: string; people: boolean }
  months_by: 'salary' | 'calendar'
  /** Missing in older mocks: UAH. */
  base_currency?: string
  /** Set when this database is a copy: it takes no changes. */
  not_live?: { live_at: string | null; since: string } | null
  version?: string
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
  closed: boolean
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
  due: string
  days: number
}

export interface CycleScreen {
  headline: Headline
  stats: Stats
  categories: CategoryLine[]
  pie: PieSlice[]
  coming_up: ComingUp[]
  due_left: Money
  due_set: boolean
  bank_to: string | null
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

// The refusal of a read-only copy (NotLive in src/moneyflow/storage/marks.py): "try again" would be wrong there.
// If the texts ever differ, the fallback is shown.
const COPY_REFUSED = 'This is a copy, changes are off'
export const refusedText = (e: unknown, fallback: string): string =>
  e instanceof ApiError && e.status === 409 && e.detail === COPY_REFUSED ? e.detail : fallback

/** A page shows its error. Not for a 401 on a reload: the sign-in dialog says it, and an open form with typed text must stay. */
export const loadFailed = (q: { isError: boolean; error: Error | null; data: unknown }): boolean =>
  q.isError && !(q.data !== undefined && q.error instanceof ApiError && q.error.status === 401)

const isMock = (): boolean => import.meta.env.VITE_MOCK === '1'

async function throwApiError(res: Response, method: string): Promise<never> {
  let detail = ''
  let waiting: string | undefined
  try {
    const body = (await res.json()) as { detail?: unknown; reason?: unknown; email?: unknown }
    if (typeof body?.detail === 'string') detail = body.detail
    waiting = waitingEmail(body)
  } catch {
    // body is not JSON
  }
  if (res.status === 403 && waiting) reportRefusal(res.status, detail, method, waiting)
  else reportRefusal(res.status, detail, method)
  throw new ApiError(res.status, detail || res.statusText || `HTTP ${res.status}`)
}

async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  // With this header the sign-in proxy answers 401 to an ended session, not a redirect.
  const res = await fetch(path, { ...init, headers: { ...init.headers, 'x-requested-with': 'XMLHttpRequest' } })
  if (!res.ok) return throwApiError(res, init.method ?? 'GET')
  return res
}

async function request<T>(path: string, params: Record<string, string | undefined>): Promise<T> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) query.set(key, value)
  }
  const qs = query.toString()
  const res = await apiFetch(qs ? `${path}?${qs}` : path)
  return (await res.json()) as T
}

const mockColours = new Map<string, string>()

export function resetMockColours(): void {
  mockColours.clear()
}

export async function putCategoryColour(name: string, colour: string): Promise<{ category: string; colour: string }> {
  if (isMock()) {
    mockColours.set(name, colour)
    return { category: name, colour }
  }
  return send(`/api/categories/${encodeURIComponent(name)}/colour`, 'PUT', { colour })
}

async function send<T>(path: string, method: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['content-type'] = 'application/json'
  const res = await apiFetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  return (await res.json()) as T
}

const enc = encodeURIComponent
const catPath = (category: string): string => `/api/categories/${enc(category)}`
const subPath = (category: string, sub: string): string => `${catPath(category)}/subcategories/${enc(sub)}`

let mockCats: CatEntry[] | null = null

export function resetMockCategories(): void {
  mockCats = null
}

async function mockBase(): Promise<CatEntry[]> {
  return (await import('./mocks/categories.json')).default.categories as unknown as CatEntry[]
}

async function mockEdit<T>(change: (cats: CatEntry[], base: CatEntry[]) => T): Promise<T> {
  const base = await mockBase()
  if (mockCats === null) mockCats = structuredClone(base)
  return change(mockCats, base)
}

function mockName(name: string): void {
  if (name.length < 1 || name.length > 60 || /[/|]/.test(name)) {
    throw new ApiError(400, 'name must be 1-60 characters, without / or |')
  }
}

function mockCategory(cats: CatEntry[], name: string): CatEntry {
  const found = cats.find((c) => c.category === name)
  if (!found) throw new ApiError(404, 'no such category')
  return found
}

function mockNewSub(entry: CatEntry, name: string): void {
  mockName(name)
  if (entry.subcategories.includes(name)) throw new ApiError(409, 'already exists')
}

const mockUsed = (): ApiError => new ApiError(409, 'used by: mock data')

const mockAddCategory = (name: string) =>
  mockEdit((cats) => {
    mockName(name)
    if (cats.some((c) => c.category === name)) throw new ApiError(409, 'already exists')
    cats.push({ category: name, subcategories: [] })
    return { category: name }
  })

const mockRenameCategory = (name: string, newName: string) =>
  mockEdit((cats) => {
    const entry = mockCategory(cats, name)
    mockName(newName)
    if (newName !== name && cats.some((c) => c.category === newName)) throw new ApiError(409, 'already exists')
    entry.category = newName
    return { category: newName }
  })

const mockRemoveCategory = (name: string) =>
  mockEdit((cats, base) => {
    const entry = mockCategory(cats, name)
    if (base.some((c) => c.category === name)) throw mockUsed()
    cats.splice(cats.indexOf(entry), 1)
    return { removed: name }
  })

const mockAddSub = (category: string, name: string) =>
  mockEdit((cats) => {
    const entry = mockCategory(cats, category)
    mockNewSub(entry, name)
    entry.subcategories.push(name)
    return { category, subcategory: name }
  })

const mockRenameSub = (category: string, sub: string, newName: string) =>
  mockEdit((cats) => {
    const entry = mockCategory(cats, category)
    const at = entry.subcategories.indexOf(sub)
    if (at < 0) throw new ApiError(404, 'no such subcategory')
    if (newName !== sub) mockNewSub(entry, newName)
    entry.subcategories[at] = newName
    return { category, subcategory: newName }
  })

const mockRemoveSub = (category: string, sub: string) =>
  mockEdit((cats, base) => {
    const entry = mockCategory(cats, category)
    const at = entry.subcategories.indexOf(sub)
    if (at < 0) throw new ApiError(404, 'no such subcategory')
    if (base.find((c) => c.category === category)?.subcategories.includes(sub)) throw mockUsed()
    entry.subcategories.splice(at, 1)
    return { removed: sub }
  })

export async function addCategory(name: string): Promise<{ category: string }> {
  if (isMock()) return mockAddCategory(name)
  return send('/api/categories', 'POST', { name })
}

export async function renameCategory(name: string, newName: string): Promise<{ category: string }> {
  if (isMock()) return mockRenameCategory(name, newName)
  return send(catPath(name), 'PATCH', { name: newName })
}

export async function removeCategory(name: string): Promise<{ removed: string }> {
  if (isMock()) return mockRemoveCategory(name)
  return send(catPath(name), 'DELETE')
}

export async function addSubcategory(category: string, name: string): Promise<{ category: string; subcategory: string }> {
  if (isMock()) return mockAddSub(category, name)
  return send(`${catPath(category)}/subcategories`, 'POST', { name })
}

export async function renameSubcategory(
  category: string,
  subcategory: string,
  newName: string,
): Promise<{ category: string; subcategory: string }> {
  if (isMock()) return mockRenameSub(category, subcategory, newName)
  return send(subPath(category, subcategory), 'PATCH', { name: newName })
}

export async function removeSubcategory(category: string, subcategory: string): Promise<{ removed: string }> {
  if (isMock()) return mockRemoveSub(category, subcategory)
  return send(subPath(category, subcategory), 'DELETE')
}

export interface AccountRow {
  id: string
  name: string
  kind: 'bank' | 'cash' | 'investment' | 'debt'
  owner: string
  currency: string
  balance: Money | null
  balance_uah: Money | null
  available: Money | null
  read_at: string | null
  stale: boolean
  investment?: { opening: Money; contributed: Money; withdrawn: Money; over_withdrawn: Money } | null
}

export interface AccountsTotal {
  amount: Money
  currency: string
  rates: { currency: string; rate: string; date: string }[]
  by_kind: { kind: string; amount: Money }[]
  left_out: string[]
}

export interface AccountsScreen {
  total: AccountsTotal
  accounts: AccountRow[]
}

export interface TransferRow {
  id: string
  date: string
  from_account: string
  to_account: string
  from_name: string
  to_name: string
  amount: Money
  currency: string
  note: string | null
  created_at: string
  same_as_bank_row?: string | null
}

export async function getAccounts(): Promise<AccountsScreen> {
  if (isMock()) return (await import('./mocks/accounts.json')).default as unknown as AccountsScreen
  return request<AccountsScreen>('/api/accounts', {})
}

export async function getTransfers(): Promise<TransferRow[]> {
  if (isMock()) return (await import('./mocks/transfers.json')).default as unknown as TransferRow[]
  return request<TransferRow[]>('/api/transfers', {})
}

// Mock only: a write is answered but not stored; the mock lists stay as the files hold them.
export async function recordTransfer(
  body: { date: string; from_account: string; to_account: string; amount: Money; note: string | null },
): Promise<TransferRow> {
  if (isMock()) {
    return { id: 'mock-transfer', ...body, from_name: '', to_name: '', currency: 'UAH', created_at: body.date + 'T00:00:00' }
  }
  return send<TransferRow>('/api/transfers', 'POST', body)
}

export async function undoTransfer(id: string): Promise<void> {
  if (isMock()) return
  await apiFetch(`/api/transfers/${enc(id)}`, { method: 'DELETE' })
}

export type CashEditKind = 'spending' | 'income' | 'correction'

export interface CashEdit {
  id: string
  date: string
  kind: CashEditKind
  difference: Money
  counted: Money
  category: string | null
  subcategory: string | null
  created_at: string
}

export async function getCashEdits(): Promise<CashEdit[]> {
  if (isMock()) return (await import('./mocks/cash-edits.json')).default as unknown as CashEdit[]
  return request<CashEdit[]>('/api/cash-edits', {})
}

export async function recordCashEdit(
  body: { counted: Money; expected: Money; kind: CashEditKind; category: string | null; subcategory: string | null },
): Promise<CashEdit> {
  if (isMock()) {
    const { expected, ...kept } = body
    const now = new Date().toISOString()
    const difference = fromKopecks(toKopecks(body.counted) - toKopecks(expected))
    return { id: 'mock-cash-edit', date: now.slice(0, 10), ...kept, difference, created_at: now.slice(0, 19) }
  }
  return send<CashEdit>('/api/cash-edits', 'POST', body)
}

export async function undoCashEdit(id: string): Promise<void> {
  if (isMock()) return
  await apiFetch(`/api/cash-edits/${enc(id)}`, { method: 'DELETE' })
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
  not_counted: NotCountedRow[]
}

// A transaction the operator left out of every total, with the reason typed for it.
export interface NotCountedRow {
  transaction_id: string
  date: string
  description: string
  account: string
  amount: Money
  currency: string
  note: string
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

export interface RulingSnapshot {
  category: string | null
  subcategory: string | null
}

export interface NotCountedSnapshot {
  not_counted: true
  note: string
}

export interface RulingChange {
  seq: number
  transaction_id: string
  old: RulingSnapshot | NotCountedSnapshot | SalaryMonthSnapshot | null
  new: RulingSnapshot | NotCountedSnapshot | SalaryMonthSnapshot | null
  source: string
  created_at: string
  who?: string | null
}

let mockRulingHistory: RulingChange[] = []

export function resetMockTransactions(): void {
  mockRulingHistory = []
}

const txPath = (id: string, tail: string) => `/api/transactions/${encodeURIComponent(id)}/${tail}`

function lastMockRuling(id: string): RulingChange['new'] {
  const mine = mockRulingHistory.filter((c) => c.transaction_id === id)
  return mine.length === 0 ? null : mine[mine.length - 1].new
}

function pushMockRuling(id: string, next: RulingChange['new']): void {
  mockRulingHistory.push({
    seq: mockRulingHistory.length + 1,
    transaction_id: id,
    old: lastMockRuling(id),
    new: next,
    source: 'app',
    created_at: new Date().toISOString().slice(0, 19),
  })
}

export async function putTransactionCategory(
  id: string,
  body: { category: string; subcategory: string | null },
): Promise<unknown> {
  if (isMock()) {
    pushMockRuling(id, { category: body.category, subcategory: body.subcategory })
    return {}
  }
  return send(txPath(id, 'category'), 'PUT', body)
}

export async function clearTransactionCategory(id: string): Promise<unknown> {
  if (isMock()) {
    pushMockRuling(id, null)
    return {}
  }
  return send(txPath(id, 'category'), 'DELETE')
}

export async function putNotCounted(id: string, note: string): Promise<unknown> {
  if (isMock()) {
    pushMockRuling(id, { not_counted: true, note })
    return {}
  }
  return send(txPath(id, 'not-counted'), 'PUT', { note })
}

export async function clearNotCounted(id: string): Promise<unknown> {
  if (isMock()) {
    pushMockRuling(id, null)
    return {}
  }
  return send(txPath(id, 'not-counted'), 'DELETE')
}

const salaryPath = (id: string, tail = '') => `/api/salaries/${enc(id)}${tail}`

// the mock data holds no salary
function noMockSalary(): void {
  if (isMock()) throw new ApiError(404, 'no salary in the mock data')
}

export async function getSalary(id: string): Promise<Salary> {
  noMockSalary()
  return request<Salary>(salaryPath(id), {})
}

export async function previewSalaryMonth(id: string, month: string, start?: string): Promise<SalaryEffect> {
  noMockSalary()
  return request<SalaryEffect>(salaryPath(id, '/preview'), { month, start })
}

export async function previewSalaryRemoval(id: string): Promise<SalaryEffect> {
  noMockSalary()
  return request<SalaryEffect>(salaryPath(id, '/preview'), { remove: 'true' })
}

export async function putSalaryMonth(id: string, body: { month: string; start: string }): Promise<SalaryEffect> {
  noMockSalary()
  return send<SalaryEffect>(salaryPath(id, '/month'), 'PUT', body)
}

export async function removeSalaryMonth(id: string): Promise<SalaryEffect> {
  noMockSalary()
  return send<SalaryEffect>(salaryPath(id, '/month'), 'DELETE')
}

export async function getTransactionHistory(id: string): Promise<RulingChange[]> {
  if (isMock()) {
    return mockRulingHistory.filter((c) => c.transaction_id === id).slice().reverse()
  }
  return request<RulingChange[]>(txPath(id, 'history'), {})
}

export interface PlanCell {
  change?: string | null
  month: string
  amount: Money
  currency?: string | null
  native?: string | null
}

// Only subcategory cells carry a due day; category and total cells don't have the key.
export interface PlanSubCell extends PlanCell {
  due_day?: number | null
}

export interface PlanSub {
  subcategory: string | null
  cells: PlanSubCell[]
}

// Only income cells carry the payout date.
export interface IncomeCell extends PlanSubCell {
  due_prev_month?: boolean
  payout_date?: string | null
}

export interface IncomeSource {
  subcategory: string | null
  cells: IncomeCell[]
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
  income: IncomeSource[]
  income_total: PlanCell[]
  left: PlanCell[]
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
    return mockEdit((cats) => ({ categories: structuredClone(cats) }))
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
  if (cell) cell.amount = fromKopecks(toKopecks(cell.amount) + diff)
}

// Mock only: income minus spending per month; none when no month has income above zero.
function setLeft(plan: PlanScreen): void {
  const has = plan.income.some((s) => s.cells.some((c) => toKopecks(c.amount) > 0))
  const of = (cells: PlanCell[], month: string) => toKopecks(cells.find((x) => x.month === month)?.amount ?? '0')
  plan.left = has
    ? plan.months.map((month) => ({ month, amount: fromKopecks(of(plan.income_total, month) - of(plan.total, month)), change: null }))
    : []
}

const zeroCells = (months: string[]): PlanCell[] => months.map((month) => ({ month, amount: '0.00', currency: 'UAH', native: '0.00' }))

// Mock only: each cell's change against the month before; the first month has none.
function setChange(months: string[], cells: PlanCell[]): void {
  const cellOf = (month: string) => cells.find((x) => x.month === month)
  months.forEach((month, i) => {
    const cell = cellOf(month)
    if (cell) cell.change = i === 0 ? null : fromKopecks(toKopecks(cell.amount) - toKopecks(cellOf(months[i - 1]!)?.amount ?? '0'))
  })
}

// Mock only: a (category, subcategory) pair the plan lacks is added with zero cells, then the amount is applied.
// Income lines live in plan.income, not in the categories.
function addMockPlanLine(plan: PlanScreen, line: PlanLine): void {
  if (!plan.months.includes(line.month)) return
  let subs: PlanSub[] = plan.income
  if (line.category !== 'Income') {
    let cat = plan.categories.find((c) => c.category === line.category)
    if (!cat) {
      cat = { category: line.category, cells: zeroCells(plan.months), subcategories: [] }
      plan.categories.push(cat)
    }
    subs = cat.subcategories
  }
  let sub = subs.find((s) => (s.subcategory ?? '') === line.subcategory)
  if (!sub) {
    const cells = zeroCells(plan.months)
    const undated = { due_day: null, due_prev_month: false, payout_date: null }
    sub = { subcategory: line.subcategory === '' ? null : line.subcategory, cells: line.category === 'Income' ? cells.map((c) => ({ ...c, ...undated })) : cells }
    subs.push(sub)
  }
  const cell = sub.cells.find((x) => x.month === line.month)
  if (!cell) return
  applyMockPlanEdit(plan, line)
}

// Mock only: no currency conversion. The new amount is written to native and amount alike,
// and the difference goes to that month's category and total cells.
function applyMockPlanEdit(plan: PlanScreen, line: PlanLine): void {
  const income = line.category === 'Income'
  const cat = income ? undefined : plan.categories.find((c) => c.category === line.category)
  const sub = (income ? plan.income : cat?.subcategories)?.find((s) => (s.subcategory ?? '') === line.subcategory)
  const cell = sub?.cells.find((x) => x.month === line.month)
  if (!sub || !cell) {
    addMockPlanLine(plan, line)
    return
  }
  const diff = toKopecks(line.amount) - toKopecks(cell.amount)
  cell.native = line.amount
  cell.amount = line.amount
  addAmount(cat?.cells.find((x) => x.month === line.month), diff)
  addAmount((income ? plan.income_total : plan.total).find((x) => x.month === line.month), diff)
  setChange(plan.months, sub.cells)
  if (cat) setChange(plan.months, cat.cells)
  setLeft(plan)
}

export async function putPlanAmount(line: PlanLine): Promise<PlanLine> {
  if (isMock()) {
    mockPlanEdits.push({ ...line })
    return { ...line }
  }
  return send<PlanLine>('/api/plan', 'PUT', line)
}

export interface PlanDueDay {
  month: string
  category: string
  subcategory: string
  due_day: number | null
  forward: boolean
  previous_month?: boolean
}

export async function putPlanDueDay(body: PlanDueDay): Promise<{ updated: number }> {
  if (isMock()) return { updated: 1 }
  return send<{ updated: number }>('/api/plan/due-day', 'PUT', body)
}

export interface PlanClosed {
  month: string
  category: string
  subcategory: string
  closed: boolean
}

export async function putPlanClosed(body: PlanClosed): Promise<{ updated: number }> {
  if (isMock()) return { updated: 1 }
  return send<{ updated: number }>('/api/plan/closed', 'PUT', body)
}

export interface BankLoad {
  can_load: boolean
  state: 'never' | 'starting' | 'going' | 'done' | 'failed'
  run: string | null
  by: 'button' | 'schedule' | null
  started_at: string | null
  ended_at: string | null
  last_ok_at: string | null
  progress: {
    step: number | null
    steps: number | null
    share: number
    doing: 'statement' | 'balances' | 'save' | null
    grew: boolean
    minutes_left: number | null
  } | null
  result: { added: number; changed: number; balances_ok: boolean | null; differences: number } | null
  error: { code: string; person?: string | null } | null
  held: { id: string; description: string; day: string; amount: Money; currency: string; account: string; reason: string; comment: string }[]
  answers_changed: {
    id: string
    description: string
    comment: string
    day: string
    amount: Money
    currency: string
    account: string
    category: string | null
    subcategory: string | null
  }[]
}

export async function getBankLoad(): Promise<BankLoad> {
  if (isMock()) return (await import('./mocks/bank-load.json')).default as unknown as BankLoad
  return request<BankLoad>('/api/bank-load', {})
}

export async function startBankLoad(): Promise<{ status: 202 | 409 | 503; load: BankLoad }> {
  if (isMock()) return { status: 202, load: await getBankLoad() }
  // not apiFetch: a 409 and a 503 carry the state of the load
  const res = await fetch('/api/bank-load', { method: 'POST', headers: { 'x-requested-with': 'XMLHttpRequest' } })
  if (!res.ok) {
    const load = res.status === 409 || res.status === 503 ? ((await res.clone().json().catch(() => null)) as BankLoad | null) : null
    if (!load?.state) return throwApiError(res, 'POST')
    return { status: res.status as 409 | 503, load }
  }
  return { status: 202, load: (await res.json()) as BankLoad }
}

const heldPath = (id: string): string => `/api/bank-load/held/${enc(id)}`

export async function settleAsSpending(id: string, body: { category: string; subcategory: string | null }): Promise<BankLoad> {
  if (isMock()) return getBankLoad()
  return send<BankLoad>(`${heldPath(id)}/spending`, 'POST', body)
}

export async function leaveHeldOut(id: string, note: string): Promise<BankLoad> {
  if (isMock()) return getBankLoad()
  return send<BankLoad>(`${heldPath(id)}/not-counted`, 'POST', { note })
}

export async function seenAnswerChanged(id: string): Promise<BankLoad> {
  if (isMock()) return getBankLoad()
  return send<BankLoad>(`/api/bank-load/answers-changed/${enc(id)}/seen`, 'POST')
}

export type Role = 'owner' | 'editor' | 'closed' | 'waiting'

export interface Person {
  email: string
  role: Role
  listed: boolean
  you: boolean
}

let mockPeople: Person[] | null = null

async function mockPeopleList(): Promise<Person[]> {
  mockPeople ??= structuredClone((await import('./mocks/people.json')).default as Person[])
  return mockPeople
}

export async function getPeople(): Promise<Person[]> {
  if (isMock()) return structuredClone(await mockPeopleList())
  return request<Person[]>('/api/people', {})
}

export async function setRole(email: string, role: Role): Promise<Person> {
  if (isMock()) {
    const found = (await mockPeopleList()).find((p) => p.email === email)
    if (!found) throw new ApiError(404, 'no such person')
    found.role = role
    return { ...found }
  }
  return send(`/api/people/${enc(email)}`, 'PUT', { role })
}
