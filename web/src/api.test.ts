import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, getCategories, getCycle, getMeta, getMonths, getPlan, getTransactions, putCategoryColour, putPlanAmount, resetMockColours, resetMockPlan } from './api'
import type { MonthsScreen, PlanScreen, TransactionsScreen } from './api'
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

beforeEach(() => {
  resetMockColours()
  resetMockPlan()
})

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
  it('takes no arguments and sends no query params', async () => {
    const fetchMock = stubFetch(okResponse({ categories: [] }))
    await getCategories().catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.pathname).toBe('/api/categories')
    expect(url.search).toBe('')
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

  it('answers getCategories from the one mock file without fetch', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    const expected = catMocks['./mocks/categories.json']
    expect(expected).toBeDefined()
    await expect(getCategories()).resolves.toEqual(expected)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('putCategoryColour', () => {
  const putOk = (body: unknown = { category: 'Food', colour: '#aabbcc' }) =>
    stubFetch({ ok: true, status: 200, json: async () => body })

  it('sends PUT to the encoded path with the bearer header and the JSON body', async () => {
    const fetchMock = putOk({ category: 'Eating out & more', colour: '#aabbcc' })
    const out = await putCategoryColour('Eating out & more', '#aabbcc', 'tok-1')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/categories/' + encodeURIComponent('Eating out & more') + '/colour')
    expect(init.method).toBe('PUT')
    const headers = init.headers as Record<string, string>
    expect(headers['content-type']).toBe('application/json')
    expect(headers.authorization).toBe('Bearer tok-1')
    expect(JSON.parse(String(init.body))).toEqual({ colour: '#aabbcc' })
    expect(out).toEqual({ category: 'Eating out & more', colour: '#aabbcc' })
  })

  it.each([
    [400, 'colour must be #rrggbb'],
    [401, 'bad token'],
    [403, 'writes are off'],
  ])('throws ApiError with status %i and the detail string', async (status, detail) => {
    stubFetch({ ok: false, status, statusText: 'x', json: async () => ({ detail }) })
    const err = await putCategoryColour('Food', '#aabbcc', 't').then(
      () => null,
      (e: unknown) => e,
    )
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(status)
    expect((err as ApiError).detail).toBe(detail)
  })

  it('in mock mode sends no fetch and getMeta shows the new colour over the mock file', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await putCategoryColour('Food', '#112233', '')
    expect(fetchMock).not.toHaveBeenCalled()
    const m = await getMeta()
    expect(m.category_colours.Food).toBe('#112233')
    expect(m.category_colours.Rent).toBe(meta.category_colours.Rent)
  })

  it('resetMockColours clears the override', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    await putCategoryColour('Food', '#112233', '')
    resetMockColours()
    const m = await getMeta()
    expect(m.category_colours.Food).toBe(meta.category_colours.Food)
  })
})

describe('putPlanAmount', () => {
  const LINE = { month: '2099-03', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '1234.50' }

  it('sends PUT /api/plan with the bearer header and the JSON body', async () => {
    const fetchMock = stubFetch({ ok: true, status: 200, json: async () => LINE })
    await putPlanAmount(LINE, 'tok-1').catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/plan')
    expect(init.method).toBe('PUT')
    const headers = init.headers as Record<string, string>
    expect(headers['content-type']).toBe('application/json')
    expect(headers.authorization).toBe('Bearer tok-1')
    expect(JSON.parse(String(init.body))).toEqual(LINE)
  })

  it('resolves with the parsed body on 2xx', async () => {
    stubFetch({ ok: true, status: 200, json: async () => LINE })
    await expect(putPlanAmount(LINE, 'tok-1')).resolves.toEqual(LINE)
  })

  it.each([
    [400, 'amount must be a positive number'],
    [401, 'write token missing or wrong'],
  ])('throws ApiError with status %i and the detail string', async (status, detail) => {
    stubFetch({ ok: false, status, statusText: 'x', json: async () => ({ detail }) })
    const err = await putPlanAmount(LINE, 't').then(
      () => null,
      (e: unknown) => e,
    )
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(status)
    expect((err as ApiError).detail).toBe(detail)
  })

  describe('in mock mode', () => {
    const cell = (p: PlanScreen, cat: string, sub: string, month: string) =>
      p.categories.find((c) => c.category === cat)!.subcategories.find((s) => s.subcategory === sub)!.cells.find((x) => x.month === month)!
    const catCell = (p: PlanScreen, cat: string, month: string) =>
      p.categories.find((c) => c.category === cat)!.cells.find((x) => x.month === month)!
    const totCell = (p: PlanScreen, month: string) => p.total.find((x) => x.month === month)!

    it('sends no fetch and getPlan shows the new native and amount on that cell', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const fetchMock = stubFetch(okResponse({}))
      await putPlanAmount(LINE, 'tok-1').catch(() => undefined)
      expect(fetchMock).not.toHaveBeenCalled()
      const p = await getPlan('UAH')
      expect(cell(p, 'Food', 'Groceries', '2099-03').native).toBe('1234.50')
      expect(cell(p, 'Food', 'Groceries', '2099-03').amount).toBe('1234.50')
    })

    it('adds the difference to that month category and Total, and leaves other months alone', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const before = await getPlan('UAH')
      await putPlanAmount(LINE, 'tok-1').catch(() => undefined)
      const after = await getPlan('UAH')
      const diff = Number(LINE.amount) - Number(cell(before, 'Food', 'Groceries', '2099-03').amount)
      expect(diff).not.toBe(0) // positive control: the write changes something
      expect(Number(cell(after, 'Food', 'Groceries', '2099-03').amount)).toBe(Number(LINE.amount))
      expect(Number(catCell(after, 'Food', '2099-03').amount)).toBeCloseTo(Number(catCell(before, 'Food', '2099-03').amount) + diff, 2)
      expect(Number(totCell(after, '2099-03').amount)).toBeCloseTo(Number(totCell(before, '2099-03').amount) + diff, 2)
      expect(catCell(after, 'Food', '2099-04').amount).toBe(catCell(before, 'Food', '2099-04').amount)
      expect(totCell(after, '2099-04').amount).toBe(totCell(before, '2099-04').amount)
    })

    it('does the same in the ALL mock', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const before = await getPlan('ALL')
      await putPlanAmount(LINE, 'tok-1').catch(() => undefined)
      const after = await getPlan('ALL')
      expect(cell(after, 'Food', 'Groceries', '2099-03').native).toBe('1234.50')
      const diff = Number(LINE.amount) - Number(cell(before, 'Food', 'Groceries', '2099-03').amount)
      expect(Number(totCell(after, '2099-03').amount)).toBeCloseTo(Number(totCell(before, '2099-03').amount) + diff, 2)
    })

    it('resetMockPlan restores the mock file values', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const before = await getPlan('UAH')
      await putPlanAmount(LINE, 'tok-1').catch(() => undefined)
      const changed = await getPlan('UAH')
      expect(cell(changed, 'Food', 'Groceries', '2099-03').native).toBe('1234.50') // positive control
      resetMockPlan()
      const after = await getPlan('UAH')
      expect(cell(after, 'Food', 'Groceries', '2099-03').native).toBe(cell(before, 'Food', 'Groceries', '2099-03').native)
      expect(totCell(after, '2099-03').amount).toBe(totCell(before, '2099-03').amount)
    })
  })
})
