import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, getCategories, getCycle, getMeta, getMonths, getPlan, getTransactions } from './api'
import type { MonthsScreen, TransactionsScreen } from './api'
import cycleAll from './mocks/cycle.ALL.json'
import cycleUah from './mocks/cycle.json'
import cycleUsd from './mocks/cycle.USD.json'
import meta from './mocks/meta.json'
import monthsAll from './mocks/months.ALL.json'
import monthsUah from './mocks/months.json'
import monthsUsd from './mocks/months.USD.json'
import txAll from './mocks/transactions.ALL.json'
import txUah from './mocks/transactions.json'
import txUsd from './mocks/transactions.USD.json'

function okResponse(body: unknown) {
  return { ok: true, status: 200, json: async () => body }
}

function stubFetch(response: unknown) {
  const fetchMock = vi.fn(async () => response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function calledUrl(fetchMock: ReturnType<typeof stubFetch>): URL {
  const first = fetchMock.mock.calls[0] as unknown as [string | URL | Request]
  return new URL(String(first[0]), 'http://localhost')
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

describe('getMeta', () => {
  it('calls the meta route', async () => {
    const fetchMock = stubFetch(okResponse(meta))
    await getMeta().catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(calledUrl(fetchMock).pathname).toBe('/api/meta')
  })

  it('returns the parsed body on 2xx', async () => {
    stubFetch(okResponse(meta))
    await expect(getMeta()).resolves.toEqual(meta)
  })
})

describe('getCycle', () => {
  it('sends month and currency as query params', async () => {
    const fetchMock = stubFetch(okResponse(cycleUsd))
    await getCycle('2099-01', 'USD').catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.pathname).toBe('/api/cycle')
    expect(url.searchParams.get('month')).toBe('2099-01')
    expect(url.searchParams.get('currency')).toBe('USD')
  })

  it('leaves month out when it is undefined', async () => {
    const fetchMock = stubFetch(okResponse(cycleUah))
    await getCycle(undefined, 'UAH').catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.searchParams.has('month')).toBe(false)
    expect(url.searchParams.get('currency')).toBe('UAH')
  })

  it('returns the parsed body on 2xx', async () => {
    stubFetch(okResponse(cycleUah))
    await expect(getCycle('2099-01', 'UAH')).resolves.toEqual(cycleUah)
  })

  it('throws an ApiError with status and detail on a 404', async () => {
    stubFetch({ ok: false, status: 404, json: async () => ({ detail: 'no such month' }) })
    const err = await getCycle('2000-01', 'UAH').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(404)
    expect((err as ApiError).detail).toBe('no such month')
  })
})

const monthsBody: MonthsScreen = {
  averages: { income: '1000.00', plan: '800.00', spent: '300.00', balance: '700.00', cycles_counted: 1 },
  overview: [
    { month: '2099-01', open: false, income: '1000.00', plan: '800.00', spent: '300.00', balance: '700.00', days_left: null },
  ],
  history: {
    months: ['2099-01'],
    rows: [{ category: 'Food', cells: [{ month: '2099-01', spent: '120.50', plan: '300.00', count: 3 }] }],
  },
}

const txBody: TransactionsScreen = { month: '2099-01', to_review: [], groups: [] }

describe('getMonths', () => {
  it('sends currency as a query param', async () => {
    const fetchMock = stubFetch(okResponse(monthsBody))
    await getMonths('USD').catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.pathname).toBe('/api/months')
    expect(url.searchParams.get('currency')).toBe('USD')
  })

  it('returns the parsed body on 2xx', async () => {
    stubFetch(okResponse(monthsBody))
    await expect(getMonths('UAH')).resolves.toEqual(monthsBody)
  })

  it('throws an ApiError with the status on a non-ok response', async () => {
    stubFetch({ ok: false, status: 503, json: async () => ({ detail: 'down' }) })
    const err = await getMonths('UAH').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(503)
  })
})

describe('getTransactions', () => {
  it('sends month, currency, category and text', async () => {
    const fetchMock = stubFetch(okResponse(txBody))
    await getTransactions({ month: '2099-01', category: 'Food', text: 'milk', currency: 'USD' }).catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.pathname).toBe('/api/transactions')
    expect(url.searchParams.get('month')).toBe('2099-01')
    expect(url.searchParams.get('currency')).toBe('USD')
    expect(url.searchParams.get('category')).toBe('Food')
    expect(url.searchParams.get('text')).toBe('milk')
  })

  it('leaves category and text out when not given, and drops empty text', async () => {
    const fetchMock = stubFetch(okResponse(txBody))
    await getTransactions({ month: '2099-01', text: '', currency: 'UAH' }).catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.searchParams.get('month')).toBe('2099-01')
    expect(url.searchParams.has('category')).toBe(false)
    expect(url.searchParams.has('text')).toBe(false)
  })

  it('returns the parsed body on 2xx', async () => {
    stubFetch(okResponse(txBody))
    await expect(getTransactions({ month: '2099-01', currency: 'UAH' })).resolves.toEqual(txBody)
  })

  it('throws an ApiError with the status on a non-ok response', async () => {
    stubFetch({ ok: false, status: 404, json: async () => ({ detail: 'no such month' }) })
    const err = await getTransactions({ month: '2000-01', currency: 'UAH' }).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(404)
  })
})

describe('VITE_MOCK', () => {
  it.each([
    ['UAH', cycleUah],
    ['USD', cycleUsd],
    ['ALL', cycleAll],
  ] as const)('answers getCycle for %s from the mock file without fetch', async (currency, expected) => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await expect(getCycle(undefined, currency)).resolves.toEqual(expected)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it.each([
    ['UAH', monthsUah],
    ['USD', monthsUsd],
    ['ALL', monthsAll],
  ] as const)('answers getMonths for %s from the mock file without fetch', async (currency, expected) => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await expect(getMonths(currency)).resolves.toEqual(expected)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it.each([
    ['UAH', txUah],
    ['USD', txUsd],
    ['ALL', txAll],
  ] as const)('answers getTransactions for %s from the mock file without fetch', async (currency, expected) => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await expect(getTransactions({ month: '2099-01', currency })).resolves.toEqual(expected)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('answers getMeta from the mock file without fetch', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await expect(getMeta()).resolves.toEqual(meta)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

const planMocks = import.meta.glob('./mocks/plan*.json', { eager: true, import: 'default' })
const catMocks = import.meta.glob('./mocks/categories*.json', { eager: true, import: 'default' })

describe('getPlan', () => {
  it('sends currency as a query param', async () => {
    const fetchMock = stubFetch(okResponse({ months: [], categories: [], total: [] }))
    await getPlan('USD').catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.pathname).toBe('/api/plan')
    expect(url.searchParams.get('currency')).toBe('USD')
  })
})

describe('getCategories', () => {
  it('sends month and currency as query params', async () => {
    const fetchMock = stubFetch(okResponse({ month: '2099-01', categories: [] }))
    await getCategories({ month: '2099-01', currency: 'USD' }).catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.pathname).toBe('/api/categories')
    expect(url.searchParams.get('month')).toBe('2099-01')
    expect(url.searchParams.get('currency')).toBe('USD')
  })
})

describe('VITE_MOCK plan and categories', () => {
  it.each([
    ['UAH', './mocks/plan.json'],
    ['USD', './mocks/plan.USD.json'],
    ['ALL', './mocks/plan.ALL.json'],
  ] as const)('answers getPlan for %s from the mock file without fetch', async (currency, path) => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    const expected = planMocks[path]
    expect(expected).toBeDefined()
    await expect(getPlan(currency)).resolves.toEqual(expected)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it.each([
    ['UAH', './mocks/categories.json'],
    ['USD', './mocks/categories.USD.json'],
    ['ALL', './mocks/categories.ALL.json'],
  ] as const)('answers getCategories for %s from the mock file without fetch', async (currency, path) => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    const expected = catMocks[path]
    expect(expected).toBeDefined()
    await expect(getCategories({ month: '2099-01', currency })).resolves.toEqual(expected)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
