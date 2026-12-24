import { afterEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'

const LINE = { month: '2099-03', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '1234.50' } as const
const CASH = { counted: '950.00', expected: '1250.00', kind: 'correction', category: null, subcategory: null } as const
const TRANSFER = { date: '2099-01-01', from_account: 'cash-1', to_account: 'p-alex', amount: '300.00', note: '' }

const writes: [string, () => Promise<unknown>][] = [
  ['putCategoryColour', () => api.putCategoryColour('Food', '#aabbcc')],
  ['addCategory', () => api.addCategory('Pets')],
  ['renameCategory', () => api.renameCategory('Food', 'Dining')],
  ['removeCategory', () => api.removeCategory('Food')],
  ['addSubcategory', () => api.addSubcategory('Food', 'Fish')],
  ['renameSubcategory', () => api.renameSubcategory('Food', 'Fish', 'Snacks')],
  ['removeSubcategory', () => api.removeSubcategory('Food', 'Fish')],
  ['recordTransfer', () => api.recordTransfer(TRANSFER)],
  ['undoTransfer', () => api.undoTransfer('t-1')],
  ['recordCashEdit', () => api.recordCashEdit(CASH)],
  ['undoCashEdit', () => api.undoCashEdit('ce-1')],
  ['putTransactionCategory', () => api.putTransactionCategory('tx-1', { category: 'Fun', subcategory: null })],
  ['clearTransactionCategory', () => api.clearTransactionCategory('tx-1')],
  ['putPlanAmount', () => api.putPlanAmount(LINE)],
  ['putPlanDueDay', () => api.putPlanDueDay({ month: '2099-03', category: 'Food', subcategory: 'Groceries', due_day: 15, forward: false })],
  ['putPlanClosed', () => api.putPlanClosed({ month: '2099-03', category: 'Food', subcategory: 'Groceries', closed: true })],
]

afterEach(() => vi.unstubAllGlobals())

describe('write requests carry no authorization header', () => {
  it.each(writes)('%s', async (_name, call) => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      void input
      void init
      return new Response('{}', { status: 200 })
    })
    vi.stubGlobal('fetch', fetchMock)
    await call().catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const names = Object.keys(fetchMock.mock.calls[0]?.[1]?.headers ?? {}).map((h) => h.toLowerCase())
    expect(names).not.toContain('authorization')
  })
})
