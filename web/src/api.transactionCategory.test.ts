import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearTransactionCategory, getTransactionHistory, putTransactionCategory, resetMockTransactions } from './api'

const okJson = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })

function stubFetch(body: unknown = {}) {
  const fn = vi.fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>(() => Promise.resolve(okJson(body)))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  resetMockTransactions()
})

// MF-31/T5 item 1
describe('transaction category api', () => {
  it('putTransactionCategory sends PUT /api/transactions/{id}/category with the bearer token and the JSON body', async () => {
    const fetchMock = stubFetch({})
    await putTransactionCategory('tx-2', { category: 'Fun', subcategory: 'Cinema' }, 'tok-1')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toBe('/api/transactions/tx-2/category')
    expect(init?.method).toBe('PUT')
    expect((init?.headers as Record<string, string>).authorization).toBe('Bearer tok-1')
    expect(JSON.parse(String(init?.body))).toEqual({ category: 'Fun', subcategory: 'Cinema' })
  })

  it('putTransactionCategory sends subcategory null for "none"', async () => {
    const fetchMock = stubFetch({})
    await putTransactionCategory('tx-2', { category: 'Eating out', subcategory: null }, 'tok-1')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))).toEqual({ category: 'Eating out', subcategory: null })
  })

  it('clearTransactionCategory sends DELETE /api/transactions/{id}/category with the bearer token', async () => {
    const fetchMock = stubFetch({})
    await clearTransactionCategory('tx-2', 'tok-2')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toBe('/api/transactions/tx-2/category')
    expect(init?.method).toBe('DELETE')
    expect((init?.headers as Record<string, string>).authorization).toBe('Bearer tok-2')
  })

  it('getTransactionHistory reads GET /api/transactions/{id}/history', async () => {
    const rows = [
      { seq: 1, transaction_id: 'tx-2', old: null, new: { category: 'Fun', subcategory: 'Cinema' }, source: 'app', created_at: '2099-01-04T10:30:00' },
    ]
    const fetchMock = stubFetch(rows)
    await expect(getTransactionHistory('tx-2')).resolves.toEqual(rows)
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe('/api/transactions/tx-2/history')
  })

  it('in mock mode put and clear change an in-memory store that resetMockTransactions() empties, without fetch', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch({})
    expect(await getTransactionHistory('tx-2')).toEqual([])
    await putTransactionCategory('tx-2', { category: 'Fun', subcategory: 'Cinema' }, 't')
    const afterPut = await getTransactionHistory('tx-2')
    expect(afterPut).toHaveLength(1)
    expect(afterPut[0].new).toMatchObject({ category: 'Fun', subcategory: 'Cinema' })
    await clearTransactionCategory('tx-2', 't')
    expect(await getTransactionHistory('tx-2')).toHaveLength(2)
    expect(await getTransactionHistory('tx-other')).toEqual([])
    resetMockTransactions()
    expect(await getTransactionHistory('tx-2')).toEqual([])
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
