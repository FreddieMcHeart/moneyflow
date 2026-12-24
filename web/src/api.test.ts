import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import accountsMock from './mocks/accounts.json'
import transfersMock from './mocks/transfers.json'
import { getAccounts, getTransfers } from './api'
import { addCategory, addSubcategory, ApiError, getCategories, getCycle, getMeta, getMonths, getPlan, getTransactions, putCategoryColour, putPlanAmount, putPlanDueDay, putPlanClosed, removeCategory, removeSubcategory, renameCategory, renameSubcategory, resetMockCategories, resetMockColours, resetMockPlan } from './api'
import type { MonthsScreen, PlanScreen, TransactionsScreen } from './api'
import mockCategories from './mocks/categories.json'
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
  resetMockCategories()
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

const txBody: TransactionsScreen = { month: '2099-01', not_counted: [], to_review: [], groups: [] }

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

describe('VITE_MOCK accounts and transfers (MF-36/T3)', () => {
  it('getAccounts and getTransfers answer from the mock files without fetch', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await expect(getAccounts()).resolves.toEqual(accountsMock)
    await expect(getTransfers()).resolves.toEqual(transfersMock)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('the mock files hold invented people only (Alex, Bella, Chris), cash 1250.00', () => {
    const a = accountsMock as unknown as { accounts: { kind: string; name: string; balance: string }[] }
    expect(a.accounts.filter((r) => r.kind === 'cash').map((r) => r.balance)).toEqual(['1250.00'])
    const debts = a.accounts.filter((r) => r.kind === 'debt')
    expect(Object.fromEntries(debts.map((d) => [d.name, d.balance]))).toEqual({ Alex: '800.00', Bella: '2400.00', Chris: '0.00' })
    expect((transfersMock as unknown[]).length).toBeGreaterThan(0)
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

  it('sends PUT to the encoded path with the JSON body and no authorization header', async () => {
    const fetchMock = putOk({ category: 'Eating out & more', colour: '#aabbcc' })
    const out = await putCategoryColour('Eating out & more', '#aabbcc')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/categories/' + encodeURIComponent('Eating out & more') + '/colour')
    expect(init.method).toBe('PUT')
    const headers = init.headers as Record<string, string>
    expect(headers['content-type']).toBe('application/json')
    expect(headers).not.toHaveProperty('authorization')
    expect(JSON.parse(String(init.body))).toEqual({ colour: '#aabbcc' })
    expect(out).toEqual({ category: 'Eating out & more', colour: '#aabbcc' })
  })

  it.each([
    [400, 'colour must be #rrggbb'],
    [401, 'not signed in'],
    [403, 'writes are off'],
  ])('throws ApiError with status %i and the detail string', async (status, detail) => {
    stubFetch({ ok: false, status, statusText: 'x', json: async () => ({ detail }) })
    const err = await putCategoryColour('Food', '#aabbcc').then(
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
    await putCategoryColour('Food', '#112233')
    expect(fetchMock).not.toHaveBeenCalled()
    const m = await getMeta()
    expect(m.category_colours.Food).toBe('#112233')
    expect(m.category_colours.Rent).toBe(meta.category_colours.Rent)
  })

  it('resetMockColours clears the override', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    await putCategoryColour('Food', '#112233')
    resetMockColours()
    const m = await getMeta()
    expect(m.category_colours.Food).toBe(meta.category_colours.Food)
  })
})

describe('putPlanDueDay', () => {
  const BODY = { month: '2099-03', category: 'Subscriptions', subcategory: 'Music', due_day: 15, forward: true }
  const answer = () => stubFetch({ ok: true, status: 200, json: async () => ({ updated: 4 }) })
  const sent = async (fetchMock: ReturnType<typeof stubFetch>, body: Omit<typeof BODY, 'due_day'> & { due_day: number | null }) => {
    await putPlanDueDay(body).catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    return { url, init }
  }

  it('sends the PUT method to /api/plan/due-day', async () => {
    const { url, init } = await sent(answer(), BODY)
    expect(url).toBe('/api/plan/due-day')
    expect(init.method).toBe('PUT')
  })

  it('sends the JSON content type and no authorization header', async () => {
    const { init } = await sent(answer(), BODY)
    const headers = init.headers as Record<string, string>
    expect(headers).not.toHaveProperty('authorization')
    expect(headers['content-type']).toBe('application/json')
  })

  it('sends exactly the given body', async () => {
    const { init } = await sent(answer(), BODY)
    expect(JSON.parse(String(init.body))).toStrictEqual(BODY)
  })

  it('sends due_day null as null, not dropped', async () => {
    const { init } = await sent(answer(), { ...BODY, due_day: null })
    expect(String(init.body)).toContain('"due_day":null')
  })

  it.each([true, false])('sends previous_month %s with an income date', async (previous_month) => {
    const body = { ...BODY, category: 'Income', subcategory: 'Main job', previous_month }
    const { init } = await sent(answer(), body)
    expect(JSON.parse(String(init.body))).toStrictEqual(body)
  })

  it('resolves with the number of updated lines', async () => {
    answer()
    await expect(putPlanDueDay(BODY)).resolves.toEqual({ updated: 4 })
  })

  it.each([
    [400, 'no plan line for this subcategory'],
    [401, 'not signed in'],
    [409, 'no open month'],
  ])('passes an error answer %i through as an ApiError with its detail', async (status, detail) => {
    stubFetch({ ok: false, status, statusText: 'x', json: async () => ({ detail }) })
    const err = await putPlanDueDay(BODY).then(
      () => null,
      (e: unknown) => e,
    )
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(status)
    expect((err as ApiError).detail).toBe(detail)
  })
})

describe('putPlanAmount', () => {
  const LINE = { month: '2099-03', category: 'Food', subcategory: 'Groceries', currency: 'UAH', amount: '1234.50' }

  it('sends PUT /api/plan with the JSON body and no authorization header', async () => {
    const fetchMock = stubFetch({ ok: true, status: 200, json: async () => LINE })
    await putPlanAmount(LINE).catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/plan')
    expect(init.method).toBe('PUT')
    const headers = init.headers as Record<string, string>
    expect(headers['content-type']).toBe('application/json')
    expect(headers).not.toHaveProperty('authorization')
    expect(JSON.parse(String(init.body))).toEqual(LINE)
  })

  it('resolves with the parsed body on 2xx', async () => {
    stubFetch({ ok: true, status: 200, json: async () => LINE })
    await expect(putPlanAmount(LINE)).resolves.toEqual(LINE)
  })

  it.each([
    [400, 'amount must be a positive number'],
    [401, 'not signed in'],
  ])('throws ApiError with status %i and the detail string', async (status, detail) => {
    stubFetch({ ok: false, status, statusText: 'x', json: async () => ({ detail }) })
    const err = await putPlanAmount(LINE).then(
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
      await putPlanAmount(LINE).catch(() => undefined)
      expect(fetchMock).not.toHaveBeenCalled()
      const p = await getPlan('UAH')
      expect(cell(p, 'Food', 'Groceries', '2099-03').native).toBe('1234.50')
      expect(cell(p, 'Food', 'Groceries', '2099-03').amount).toBe('1234.50')
    })

    it('adds the difference to that month category and Total, and leaves other months alone', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const before = await getPlan('UAH')
      await putPlanAmount(LINE).catch(() => undefined)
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
      await putPlanAmount(LINE).catch(() => undefined)
      const after = await getPlan('ALL')
      expect(cell(after, 'Food', 'Groceries', '2099-03').native).toBe('1234.50')
      const diff = Number(LINE.amount) - Number(cell(before, 'Food', 'Groceries', '2099-03').amount)
      expect(Number(totCell(after, '2099-03').amount)).toBeCloseTo(Number(totCell(before, '2099-03').amount) + diff, 2)
    })

    const num = (c: { amount: string }) => Number(c.amount)
    const rows = (p: PlanScreen, sub: string) => {
      const cat = p.categories.find((c) => c.category === 'Food')!
      return [cat.subcategories.find((s) => s.subcategory === sub)!.cells, cat.cells]
    }
    const changeAt = (p: PlanScreen, cells: { month: string; amount: string; change?: string | null }[], i: number) => {
      const at = (j: number) => num(cells.find((x) => x.month === p.months[j])!)
      return { got: cells.find((x) => x.month === p.months[i])!.change, want: (at(i) - at(i - 1)).toFixed(2) }
    }

    it('MF-51: recomputes change of the edited subcategory and category, that month and the next', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      await putPlanAmount(LINE).catch(() => undefined)
      const p = await getPlan('UAH')
      const m = p.months.indexOf(LINE.month)
      expect(m).toBeGreaterThan(0)
      for (const cells of rows(p, LINE.subcategory)) {
        for (const i of [m, m + 1]) {
          const { got, want } = changeAt(p, cells, i)
          expect(got, p.months[i]).toBe(want)
        }
        expect(cells.find((x) => x.month === p.months[0])!.change ?? null).toBeNull()
      }
    })

    it('MF-51: an edit of the first month leaves its change null and recomputes the next', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const month = (await getPlan('UAH')).months[0]!
      await putPlanAmount({ ...LINE, month }).catch(() => undefined)
      const p = await getPlan('UAH')
      for (const cells of rows(p, LINE.subcategory)) {
        expect(cells.find((x) => x.month === month)!.change ?? null).toBeNull()
        const { got, want } = changeAt(p, cells, 1)
        expect(got).toBe(want)
      }
    })

    it('MF-51: a line for a new subcategory gets change too', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      await putPlanAmount({ ...LINE, subcategory: 'Bakery test' }).catch(() => undefined)
      const p = await getPlan('UAH')
      const m = p.months.indexOf(LINE.month)
      const [subCells] = rows(p, 'Bakery test')
      expect(subCells!.find((x) => x.month === p.months[m])!.change).toBe('1234.50')
      expect(subCells!.find((x) => x.month === p.months[m + 1])!.change).toBe('-1234.50')
      expect(subCells!.find((x) => x.month === p.months[0])!.change ?? null).toBeNull()
    })

    const INC_LINE = { month: '2099-03', category: 'Income', subcategory: 'Side job', currency: 'USD', amount: '1234.56' }
    const kop = (v: string) => Math.round(Number(v) * 100)
    const money2 = (k: number) => (k / 100).toFixed(2)
    const source = (p: PlanScreen, name: string) => p.income.find((s) => s.subcategory === name)?.cells ?? []
    const at = (cells: { month: string; amount: string; change?: string | null }[], month: string) => cells.find((x) => x.month === month)
    const sumsAdd = (p: PlanScreen) => {
      for (const [i, month] of p.months.entries()) {
        const income = p.income.reduce((a, s) => a + kop(at(s.cells, month)!.amount), 0)
        expect(at(p.income_total, month)?.amount, month).toBe(money2(income))
        expect(at(p.left, month)?.amount, month).toBe(money2(income - kop(p.total[i]!.amount)))
        expect(at(p.income_total, month)?.change ?? null).toBeNull()
        expect(at(p.left, month)?.change ?? null).toBeNull()
      }
    }

    it('MF-51: the plan mocks carry two sources whose sums and left are exact, with a short month', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      for (const view of ['UAH', 'USD', 'ALL'] as const) {
        const p = await getPlan(view)
        expect(p.income.map((s) => s.subcategory)).toEqual(['Main job', 'Side job'])
        expect(p.categories.map((c) => c.category)).not.toContain('Income')
        sumsAdd(p)
        expect(p.left.some((c) => c.amount.startsWith('-')), view).toBe(true)
      }
    })

    it('MF-51: an edit of an Income line recomputes income, income_total, left and change, not spending', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const before = await getPlan('UAH')
      await putPlanAmount(INC_LINE).catch(() => undefined)
      const p = await getPlan('UAH')
      const cells = source(p, 'Side job')
      expect(at(cells, '2099-03')?.amount).toBe('1234.56')
      const m = p.months.indexOf('2099-03')
      for (const i of [m, m + 1]) {
        expect(at(cells, p.months[i]!)?.change).toBe(money2(kop(at(cells, p.months[i]!)!.amount) - kop(at(cells, p.months[i - 1]!)!.amount)))
      }
      sumsAdd(p)
      expect(p.categories).toEqual(before.categories)
      expect(p.total).toEqual(before.total)
    })

    it('MF-51: a new Income source is added to income, not to categories', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const before = await getPlan('UAH')
      await putPlanAmount({ ...INC_LINE, subcategory: 'Gifts' }).catch(() => undefined)
      const p = await getPlan('UAH')
      const cells = source(p, 'Gifts')
      expect(cells.map((c) => c.month)).toEqual(p.months)
      expect(at(cells, '2099-03')?.amount).toBe('1234.56')
      expect(at(cells, '2099-03')?.change).toBe('1234.56')
      expect(at(cells, '2099-04')?.change).toBe('-1234.56')
      expect(at(cells, p.months[0]!)?.change ?? null).toBeNull()
      sumsAdd(p)
      expect(p.categories).toEqual(before.categories)
      expect(p.total).toEqual(before.total)
    })

    it('resetMockPlan restores the mock file values', async () => {
      vi.stubEnv('VITE_MOCK', '1')
      const before = await getPlan('UAH')
      await putPlanAmount(LINE).catch(() => undefined)
      const changed = await getPlan('UAH')
      expect(cell(changed, 'Food', 'Groceries', '2099-03').native).toBe('1234.50') // positive control
      resetMockPlan()
      const after = await getPlan('UAH')
      expect(cell(after, 'Food', 'Groceries', '2099-03').native).toBe(cell(before, 'Food', 'Groceries', '2099-03').native)
      expect(totCell(after, '2099-03').amount).toBe(totCell(before, '2099-03').amount)
    })
  })
})

// MF-18/T3: category and subcategory edits.
describe('category edit requests', () => {
  const NAME = 'Eating & out'
  const SUB = 'Fish/chips & more'
  const eN = encodeURIComponent(NAME)
  const eS = encodeURIComponent(SUB)
  const cases: [string, () => Promise<unknown>, string, string, unknown, unknown][] = [
    ['addCategory', () => addCategory(NAME), 'POST', '/api/categories', { name: NAME }, { category: NAME }],
    ['renameCategory', () => renameCategory(NAME, 'Dining'), 'PATCH', '/api/categories/' + eN, { name: 'Dining' }, { category: 'Dining' }],
    ['removeCategory', () => removeCategory(NAME), 'DELETE', '/api/categories/' + eN, undefined, { removed: NAME }],
    [
      'addSubcategory',
      () => addSubcategory(NAME, SUB),
      'POST',
      '/api/categories/' + eN + '/subcategories',
      { name: SUB },
      { category: NAME, subcategory: SUB },
    ],
    [
      'renameSubcategory',
      () => renameSubcategory(NAME, SUB, 'Snacks'),
      'PATCH',
      '/api/categories/' + eN + '/subcategories/' + eS,
      { name: 'Snacks' },
      { category: NAME, subcategory: 'Snacks' },
    ],
    ['removeSubcategory', () => removeSubcategory(NAME, SUB), 'DELETE', '/api/categories/' + eN + '/subcategories/' + eS, undefined, { removed: SUB }],
  ]

  it.each(cases)('%s sends the verb to the encoded path with no authorization header and resolves the body', async (_n, call, method, path, body, reply) => {
    const fetchMock = stubFetch({ ok: true, status: 200, json: async () => reply })
    const out = await call()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe(path)
    expect(init.method).toBe(method)
    expect(init.headers ?? {}).not.toHaveProperty('authorization')
    if (body !== undefined) {
      expect((init.headers as Record<string, string>)['content-type']).toBe('application/json')
      expect(JSON.parse(String(init.body))).toEqual(body)
    }
    expect(out).toEqual(reply)
  })

  it.each(cases)('%s throws an Error carrying the detail on a non-2xx', async (_n, call) => {
    stubFetch({ ok: false, status: 409, statusText: 'x', json: async () => ({ detail: 'used by: 2 ledger rows, 1 rules' }) })
    const err = await call().then(
      () => null,
      (e: unknown) => e,
    )
    expect(err).toBeInstanceOf(Error)
    expect((err as ApiError).status).toBe(409)
    expect((err as ApiError).detail).toBe('used by: 2 ledger rows, 1 rules')
    expect((err as Error).message).toBe('used by: 2 ledger rows, 1 rules')
  })

  it.each([401, 404])('throws with status %i too', async (status) => {
    stubFetch({ ok: false, status, statusText: 'x', json: async () => ({ detail: 'no such category' }) })
    const err = await removeCategory('Food').then(
      () => null,
      (e: unknown) => e,
    )
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(status)
    expect((err as ApiError).detail).toBe('no such category')
  })
})

describe('category edits in mock mode', () => {
  const names = async () => (await getCategories()).categories.map((c) => c.category)
  const subsOf = async (cat: string) => (await getCategories()).categories.find((c) => c.category === cat)?.subcategories ?? []
  const refusal = (p: Promise<unknown>) =>
    p.then(
      () => null,
      (e: unknown) => e,
    )

  beforeEach(() => {
    vi.stubEnv('VITE_MOCK', '1')
  })

  it('sends no fetch and getCategories starts as the mock file', async () => {
    const fetchMock = stubFetch(okResponse({}))
    await addCategory('Pets')
    expect(fetchMock).not.toHaveBeenCalled()
    expect(await names()).toContain('Pets')
    expect((await names()).filter((n) => n !== 'Pets')).toEqual(mockCategories.categories.map((c) => c.category))
  })

  it('addCategory adds it to the list with no subcategories', async () => {
    await addCategory('Pets')
    expect(await names()).toContain('Pets')
    expect(await subsOf('Pets')).toEqual([])
  })

  it('renameCategory replaces the old name with the new one and keeps its subcategories', async () => {
    await renameCategory('Fun', 'Leisure')
    const list = await names()
    expect(list).toContain('Leisure')
    expect(list).not.toContain('Fun')
    expect(await subsOf('Leisure')).toEqual(['Cinema', 'Games'])
  })

  it('addSubcategory and renameSubcategory change the copy', async () => {
    await addSubcategory('Fun', 'Concerts')
    expect(await subsOf('Fun')).toContain('Concerts')
    await renameSubcategory('Fun', 'Concerts', 'Gigs')
    const subs = await subsOf('Fun')
    expect(subs).toContain('Gigs')
    expect(subs).not.toContain('Concerts')
  })

  it('removing a category in the mock file at load is refused with ApiError 409 used by: mock data', async () => {
    const err = await refusal(removeCategory('Food'))
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(409)
    expect((err as ApiError).detail).toBe('used by: mock data')
    expect(await names()).toContain('Food')
  })

  it('removing a subcategory in the mock file at load is refused with ApiError 409 used by: mock data', async () => {
    const err = await refusal(removeSubcategory('Fun', 'Cinema'))
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(409)
    expect((err as ApiError).detail).toBe('used by: mock data')
    expect(await subsOf('Fun')).toContain('Cinema')
  })

  it('a category added in the session can be removed', async () => {
    await addCategory('Pets')
    expect(await names()).toContain('Pets') // positive control
    await removeCategory('Pets')
    expect(await names()).not.toContain('Pets')
  })

  it('a subcategory added in the session can be removed', async () => {
    await addSubcategory('Fun', 'Concerts')
    expect(await subsOf('Fun')).toContain('Concerts') // positive control
    await removeSubcategory('Fun', 'Concerts')
    expect(await subsOf('Fun')).not.toContain('Concerts')
  })

  it('resetMockCategories restores the file contents', async () => {
    await addCategory('Pets')
    await renameCategory('Fun', 'Leisure')
    await addSubcategory('Transport', 'Metro')
    expect(await names()).toContain('Pets') // positive control
    resetMockCategories()
    expect(await names()).toEqual(mockCategories.categories.map((c) => c.category))
    expect(await subsOf('Fun')).toEqual(['Cinema', 'Games'])
    expect(await subsOf('Transport')).toEqual(['Fuel', 'Taxi', 'Transit'])
  })

  it('getCategories returns a fresh copy on every call, not the module object', async () => {
    const first = await getCategories()
    const second = await getCategories()
    expect(first).not.toBe(second)
    expect(first.categories[0]).not.toBe(second.categories[0])
  })
})

describe('putPlanClosed (MF-42/T5)', () => {
  const body = { month: '2099-01', category: 'Food', subcategory: 'Groceries', closed: true }

  it('sends PUT /api/plan/closed with the body and no authorization header', async () => {
    const fetchMock = stubFetch(okResponse({ updated: 2 }))
    await putPlanClosed(body)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/plan/closed')
    expect(init.method).toBe('PUT')
    expect(init.headers).toEqual({ 'content-type': 'application/json', 'x-requested-with': 'XMLHttpRequest' })
    expect(JSON.parse(String(init.body))).toEqual(body)
  })

  it('sends closed false and an empty subcategory as they are', async () => {
    const fetchMock = stubFetch(okResponse({ updated: 1 }))
    await putPlanClosed({ ...body, subcategory: '', closed: false })
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit] | undefined)?.[1]
    expect(JSON.parse(String(init?.body ?? 'null'))).toEqual({ month: '2099-01', category: 'Food', subcategory: '', closed: false })
  })

  it('returns the number of updated lines', async () => {
    stubFetch(okResponse({ updated: 2 }))
    await expect(putPlanClosed(body)).resolves.toEqual({ updated: 2 })
  })

  it('rejects with the server detail on a refusal', async () => {
    stubFetch({ ok: false, status: 409, statusText: 'Conflict', json: async () => ({ detail: 'no open month' }) })
    await expect(putPlanClosed(body)).rejects.toEqual(new ApiError(409, 'no open month'))
  })
})
