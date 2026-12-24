import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { reportRefusal } from './signIn'

vi.mock('./signIn', () => ({
  useSignIn: () => ({ kind: 'ok' }),
  reportRefusal: vi.fn(),
  startSignIn: vi.fn(),
  resetSignIn: vi.fn(),
}))

const LINE = { month: '2099-03', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '1234.50' } as const
const SUB = { month: '2099-03', category: 'Food', subcategory: 'Groceries' } as const
const CASH = { counted: '950.00', expected: '1250.00', kind: 'correction', category: null, subcategory: null } as const
const TRANSFER = { date: '2099-01-01', from_account: 'cash-1', to_account: 'p-alex', amount: '300.00', note: '' }

type Call = [string, string, () => Promise<unknown>]

const calls: Call[] = [
  ['getMeta', 'GET', () => api.getMeta()],
  ['getCycle', 'GET', () => api.getCycle(undefined, 'UAH')],
  ['getMonths', 'GET', () => api.getMonths('UAH')],
  ['getPlan', 'GET', () => api.getPlan('UAH')],
  ['getCategories', 'GET', () => api.getCategories()],
  ['getAccounts', 'GET', () => api.getAccounts()],
  ['getTransfers', 'GET', () => api.getTransfers()],
  ['getCashEdits', 'GET', () => api.getCashEdits()],
  ['getTransactions', 'GET', () => api.getTransactions({ month: '2099-01', currency: 'UAH' })],
  ['getTransactionHistory', 'GET', () => api.getTransactionHistory('tx-1')],
  ['putCategoryColour', 'PUT', () => api.putCategoryColour('Food', '#aabbcc')],
  ['addCategory', 'POST', () => api.addCategory('Pets')],
  ['renameCategory', 'PATCH', () => api.renameCategory('Food', 'Dining')],
  ['removeCategory', 'DELETE', () => api.removeCategory('Food')],
  ['addSubcategory', 'POST', () => api.addSubcategory('Food', 'Fish')],
  ['renameSubcategory', 'PATCH', () => api.renameSubcategory('Food', 'Fish', 'Snacks')],
  ['removeSubcategory', 'DELETE', () => api.removeSubcategory('Food', 'Fish')],
  ['recordTransfer', 'POST', () => api.recordTransfer(TRANSFER)],
  ['undoTransfer', 'DELETE', () => api.undoTransfer('t-1')],
  ['recordCashEdit', 'POST', () => api.recordCashEdit(CASH)],
  ['undoCashEdit', 'DELETE', () => api.undoCashEdit('ce-1')],
  ['putTransactionCategory', 'PUT', () => api.putTransactionCategory('tx-1', { category: 'Fun', subcategory: null })],
  ['clearTransactionCategory', 'DELETE', () => api.clearTransactionCategory('tx-1')],
  ['putPlanAmount', 'PUT', () => api.putPlanAmount(LINE)],
  ['putPlanDueDay', 'PUT', () => api.putPlanDueDay({ ...SUB, due_day: 15, forward: false })],
  ['putPlanClosed', 'PUT', () => api.putPlanClosed({ ...SUB, closed: true })],
]

function stub(status: number, detail: string) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    void input
    void init
    return new Response(JSON.stringify({ detail }), { status })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

beforeEach(() => vi.mocked(reportRefusal).mockClear())
afterEach(() => vi.unstubAllGlobals())

describe('every fetch says it is an XMLHttpRequest', () => {
  it.each(calls)('%s', async (_name, _method, call) => {
    const fn = stub(200, '')
    await call().catch(() => undefined)
    expect(fn).toHaveBeenCalledTimes(1)
    expect(new Headers(fn.mock.calls[0]?.[1]?.headers).get('x-requested-with')).toBe('XMLHttpRequest')
  })
})

describe('a refusal reaches the store with the method, and the call still throws', () => {
  describe.each([
    [401, 'sign in'],
    [403, 'no access'],
  ])('%i', (status, detail) => {
    it.each(calls)('%s', async (_name, method, call) => {
      stub(status, detail)
      await expect(call()).rejects.toMatchObject({ status, detail })
      expect(vi.mocked(reportRefusal).mock.calls).toEqual([[status, detail, method]])
    })
  })
})
