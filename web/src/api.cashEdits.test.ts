import { afterEach, describe, expect, it, vi } from 'vitest'
import { getCashEdits, recordCashEdit, undoCashEdit } from './api'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function stubFetch(reply: () => Response) {
  const fn = vi.fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>(() => Promise.resolve(reply()))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => {
  vi.unstubAllGlobals()
})

const EDIT = {
  id: 'ce-1',
  date: '2026-12-23',
  kind: 'spending' as const,
  difference: '-300.00',
  counted: '950.00',
  category: 'Food',
  subcategory: 'Groceries',
  created_at: '2026-12-23T10:00:00',
}
const BODY = { counted: '950.00', expected: '1250.00', kind: 'spending' as const, category: 'Food', subcategory: null }

describe('cash edit api (MF-44/T2)', () => {
  it('api: getCashEdits reads GET /api/cash-edits', async () => {
    const fetchMock = stubFetch(() => json([EDIT]))
    await expect(getCashEdits()).resolves.toEqual([EDIT])
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toBe('/api/cash-edits')
    expect(init?.method ?? 'GET').toBe('GET')
  })

  it('api: getCashEdits rejects with the server detail', async () => {
    stubFetch(() => json({ detail: 'boom' }, 500))
    await expect(getCashEdits()).rejects.toMatchObject({ status: 500, detail: 'boom' })
  })

  it('api: recordCashEdit posts the body with the bearer token', async () => {
    const fetchMock = stubFetch(() => json(EDIT, 201))
    await expect(recordCashEdit(BODY, 'tok-1')).resolves.toEqual(EDIT)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toBe('/api/cash-edits')
    expect(init?.method).toBe('POST')
    expect((init?.headers as Record<string, string>).authorization).toBe('Bearer tok-1')
    expect((init?.headers as Record<string, string>)['content-type']).toBe('application/json')
    expect(JSON.parse(String(init?.body))).toEqual(BODY)
  })

  it('api: recordCashEdit rejects with the server detail', async () => {
    stubFetch(() => json({ detail: 'cash in hand is now 1100.00' }, 409))
    await expect(recordCashEdit(BODY, 'tok-1')).rejects.toMatchObject({ status: 409, detail: 'cash in hand is now 1100.00' })
  })

  it('api: undoCashEdit sends DELETE with an encoded id and the bearer token', async () => {
    const fetchMock = stubFetch(() => new Response(null, { status: 204 }))
    await expect(undoCashEdit('ce/1 ?', 'tok-2')).resolves.toBeUndefined()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toBe('/api/cash-edits/ce%2F1%20%3F')
    expect(init?.method).toBe('DELETE')
    expect((init?.headers as Record<string, string>).authorization).toBe('Bearer tok-2')
  })

  it('api: undoCashEdit rejects with the server detail', async () => {
    stubFetch(() => json({ detail: 'no such edit' }, 404))
    await expect(undoCashEdit('ce-1', 'tok-2')).rejects.toMatchObject({ status: 404, detail: 'no such edit' })
  })
})
