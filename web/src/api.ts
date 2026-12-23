import { fromKopecks, toKopecks } from './format'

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

async function send<T>(path: string, method: string, token: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { authorization: `Bearer ${token}` };
  if (body !== undefined) headers['content-type'] = 'application/json'
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!res.ok) return throwApiError(res)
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

export async function addCategory(name: string, token: string): Promise<{ category: string }> {
  if (isMock()) return mockAddCategory(name)
  return send('/api/categories', 'POST', token, { name })
}

export async function renameCategory(name: string, newName: string, token: string): Promise<{ category: string }> {
  if (isMock()) return mockRenameCategory(name, newName)
  return send(catPath(name), 'PATCH', token, { name: newName })
}

export async function removeCategory(name: string, token: string): Promise<{ removed: string }> {
  if (isMock()) return mockRemoveCategory(name)
  return send(catPath(name), 'DELETE', token)
}

export async function addSubcategory(category: string, name: string, token: string): Promise<{ category: string; subcategory: string }> {
  if (isMock()) return mockAddSub(category, name)
  return send(`${catPath(category)}/subcategories`, 'POST', token, { name })
}

export async function renameSubcategory(
  category: string,
  subcategory: string,
  newName: string,
  token: string,
): Promise<{ category: string; subcategory: string }> {
  if (isMock()) return mockRenameSub(category, subcategory, newName)
  return send(subPath(category, subcategory), 'PATCH', token, { name: newName })
}

export async function removeSubcategory(category: string, subcategory: string, token: string): Promise<{ removed: string }> {
  if (isMock()) return mockRemoveSub(category, subcategory)
  return send(subPath(category, subcategory), 'DELETE', token)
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
  token: string,
): Promise<TransferRow> {
  if (isMock()) {
    return { id: 'mock-transfer', ...body, from_name: '', to_name: '', currency: 'UAH', created_at: body.date + 'T00:00:00' }
  }
  return send<TransferRow>('/api/transfers', 'POST', token, body)
}

export async function undoTransfer(id: string, token: string): Promise<void> {
  if (isMock()) return
  const res = await fetch(`/api/transfers/${enc(id)}`, { method: 'DELETE', headers: { authorization: `Bearer ${token}` } })
  if (!res.ok) return throwApiError(res)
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
  token: string,
): Promise<CashEdit> {
  if (isMock()) {
    const { expected, ...kept } = body
    const now = new Date().toISOString()
    const difference = fromKopecks(toKopecks(body.counted) - toKopecks(expected))
    return { id: 'mock-cash-edit', date: now.slice(0, 10), ...kept, difference, created_at: now.slice(0, 19) }
  }
  return send<CashEdit>('/api/cash-edits', 'POST', token, body)
}

export async function undoCashEdit(id: string, token: string): Promise<void> {
  if (isMock()) return
  const res = await fetch(`/api/cash-edits/${enc(id)}`, { method: 'DELETE', headers: { authorization: `Bearer ${token}` } })
  if (!res.ok) return throwApiError(res)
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

export interface RulingSnapshot {
  category: string
  subcategory: string | null
}

export interface RulingChange {
  seq: number
  transaction_id: string
  old: RulingSnapshot | null
  new: RulingSnapshot | null
  source: string
  created_at: string
}

let mockRulingHistory: RulingChange[] = []

export function resetMockTransactions(): void {
  mockRulingHistory = []
}

const txPath = (id: string, tail: string) => `/api/transactions/${encodeURIComponent(id)}/${tail}`

function lastMockRuling(id: string): RulingSnapshot | null {
  const mine = mockRulingHistory.filter((c) => c.transaction_id === id)
  return mine.length === 0 ? null : mine[mine.length - 1].new
}

function pushMockRuling(id: string, next: RulingSnapshot | null): void {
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
  token: string,
): Promise<unknown> {
  if (isMock()) {
    pushMockRuling(id, { category: body.category, subcategory: body.subcategory })
    return {}
  }
  const res = await fetch(txPath(id, 'category'), {
    method: 'PUT',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  })
  if (!res.ok) return throwApiError(res)
  return await res.json()
}

export async function clearTransactionCategory(id: string, token: string): Promise<unknown> {
  if (isMock()) {
    pushMockRuling(id, null)
    return {}
  }
  const res = await fetch(txPath(id, 'category'), {
    method: 'DELETE',
    headers: { authorization: `Bearer ${token}` },
  })
  if (!res.ok) return throwApiError(res)
  return await res.json()
}

export async function getTransactionHistory(id: string): Promise<RulingChange[]> {
  if (isMock()) {
    return mockRulingHistory.filter((c) => c.transaction_id === id).slice().reverse()
  }
  return request<RulingChange[]>(txPath(id, 'history'), {})
}

export interface PlanCell {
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
  if (cell) cell.amount = (Number(cell.amount) + diff).toFixed(2)
}

const zeroCells = (months: string[]): PlanCell[] => months.map((month) => ({ month, amount: '0.00', currency: 'UAH', native: '0.00' }))

// Mock only: a (category, subcategory) pair the plan lacks is added with zero cells, then the amount is applied.
function addMockPlanLine(plan: PlanScreen, line: PlanLine): void {
  if (!plan.months.includes(line.month)) return
  let cat = plan.categories.find((c) => c.category === line.category)
  if (!cat) {
    cat = { category: line.category, cells: zeroCells(plan.months), subcategories: [] }
    plan.categories.push(cat)
  }
  let sub = cat.subcategories.find((s) => (s.subcategory ?? '') === line.subcategory)
  if (!sub) {
    sub = { subcategory: line.subcategory === '' ? null : line.subcategory, cells: zeroCells(plan.months) }
    cat.subcategories.push(sub)
  }
  const cell = sub.cells.find((x) => x.month === line.month)
  if (!cell) return
  applyMockPlanEdit(plan, line)
}

// Mock only: no currency conversion. The new amount is written to native and amount alike,
// and the difference goes to that month's category and Total cells.
function applyMockPlanEdit(plan: PlanScreen, line: PlanLine): void {
  const cat = plan.categories.find((c) => c.category === line.category)
  const sub = cat?.subcategories.find((s) => (s.subcategory ?? '') === line.subcategory)
  const cell = sub?.cells.find((x) => x.month === line.month)
  if (!cat || !sub || !cell) {
    addMockPlanLine(plan, line)
    return
  }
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

export interface PlanDueDay {
  month: string
  category: string
  subcategory: string
  due_day: number | null
  forward: boolean
}

export async function putPlanDueDay(body: PlanDueDay, token: string): Promise<{ updated: number }> {
  if (isMock()) return { updated: 1 }
  const res = await fetch('/api/plan/due-day', {
    method: 'PUT',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  })
  if (!res.ok) return throwApiError(res)
  return (await res.json()) as { updated: number }
}

export interface PlanClosed {
  month: string
  category: string
  subcategory: string
  closed: boolean
}

export async function putPlanClosed(body: PlanClosed, token: string): Promise<{ updated: number }> {
  if (isMock()) return { updated: 1 }
  const res = await fetch('/api/plan/closed', {
    method: 'PUT',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  })
  if (!res.ok) return throwApiError(res)
  return (await res.json()) as { updated: number }
}
