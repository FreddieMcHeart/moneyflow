import { describe, expect, it } from 'vitest'
import type { TransactionsScreen } from '../api'
import cycleAll from './cycle.ALL.json'
import cycleUah from './cycle.json'
import cycleUsd from './cycle.USD.json'
import monthsAll from './months.ALL.json'
import monthsUah from './months.json'
import monthsUsd from './months.USD.json'
import categoriesMock from './categories.json'
import metaMock from './meta.json'
import txAll from './transactions.ALL.json'
import txUah from './transactions.json'
import txUsd from './transactions.USD.json'

// Spec 3.1: unplanned if plan == 0 and spent > 0; ok if plan == 0 and spent == 0;
// over if spent > plan; near if spent >= 0.9 * plan; else ok.
function expectedState(planStr: string, spentStr: string): string {
  const plan = Number(planStr)
  const spent = Number(spentStr)
  if (plan === 0) return spent > 0 ? 'unplanned' : 'ok'
  if (spent > plan) return 'over'
  if (spent >= 0.9 * plan) return 'near'
  return 'ok'
}

interface Line {
  plan: string
  spent: string
  state: string
  category?: string
  subcategory?: string | null
  subcategories?: Line[]
}

describe.each([
  ['cycle.json', cycleUah],
  ['cycle.USD.json', cycleUsd],
  ['cycle.ALL.json', cycleAll],
] as const)('%s mock states', (_name, data) => {
  const lines = data.categories as unknown as Line[]

  it('has a state per the spec rule on every category line', () => {
    for (const line of lines) {
      expect({ category: line.category, state: line.state }).toEqual({
        category: line.category,
        state: expectedState(line.plan, line.spent),
      })
    }
  })

  it('has a state per the spec rule on every subcategory line', () => {
    for (const line of lines) {
      for (const sub of line.subcategories ?? []) {
        expect({ category: line.category, sub: sub.subcategory, state: sub.state }).toEqual({
          category: line.category,
          sub: sub.subcategory,
          state: expectedState(sub.plan, sub.spent),
        })
      }
    }
  })
})

const cents = (s: string) => Math.round(Number(s) * 100)

// MF-31/T5 item 2
describe.each([
  ['transactions.json', txUah as unknown as TransactionsScreen],
  ['transactions.USD.json', txUsd as unknown as TransactionsScreen],
  ['transactions.ALL.json', txAll as unknown as TransactionsScreen],
] as const)('%s editable and ruled flags', (_name, data) => {
  const rows = [...data.to_review, ...data.groups.flatMap((g) => g.rows)]

  it('carries boolean editable and ruled on every row', () => {
    for (const r of rows) {
      expect({ id: r.transaction_id, editable: typeof r.editable, ruled: typeof r.ruled }).toEqual({
        id: r.transaction_id,
        editable: 'boolean',
        ruled: 'boolean',
      })
    }
  })

  it('has at least one non-editable row and one ruled row', () => {
    expect(rows.some((r) => r.editable === false)).toBe(true)
    expect(rows.some((r) => r.ruled === true)).toBe(true)
  })
})

describe.each([
  ['transactions.json', txUah as unknown as TransactionsScreen, 'UAH'],
  ['transactions.USD.json', txUsd as unknown as TransactionsScreen, 'USD'],
  ['transactions.ALL.json', txAll as unknown as TransactionsScreen, 'ALL'],
] as const)('%s consistency', (_name, data, view) => {
  const amountOf = (r: { amount: string; amount_uah: string | null }) =>
    view === 'ALL' ? (r.amount_uah as string) : r.amount

  it('has a group total equal to the sum of its rows and a count equal to its row count', () => {
    for (const g of data.groups) {
      expect(g.count).toBe(g.rows.length)
      expect(cents(g.total)).toBe(g.rows.reduce((s, r) => s + cents(amountOf(r)), 0))
    }
  })

  it('keeps every row inside the month', () => {
    for (const r of [...data.to_review, ...data.groups.flatMap((g) => g.rows)]) {
      expect(r.date.startsWith(data.month)).toBe(true)
    }
  })

  it('has one to_review row', () => {
    expect(data.to_review).toHaveLength(1)
  })

  it('carries amount_uah on every row in ALL and only rows of the view currency otherwise', () => {
    const rows = [...data.to_review, ...data.groups.flatMap((g) => g.rows)]
    for (const r of rows) {
      if (view === 'ALL') expect(r.amount_uah).not.toBeNull()
      else expect(r.currency).toBe(view)
    }
  })
})

describe.each([
  ['months.json', monthsUah],
  ['months.USD.json', monthsUsd],
  ['months.ALL.json', monthsAll],
] as const)('%s consistency', (_name, data) => {
  it('lists the overview newest first with one open month and null days_left on closed ones', () => {
    const months = data.overview.map((o) => o.month)
    expect(months).toEqual([...months].sort().reverse())
    expect(data.overview.filter((o) => o.open)).toHaveLength(1)
    for (const o of data.overview) expect(o.days_left === null).toBe(!o.open)
  })

  it('has averages equal to the mean of the closed months shown', () => {
    const closed = data.overview.filter((o) => !o.open)
    expect(data.averages.cycles_counted).toBe(closed.length)
    for (const k of ['income', 'plan', 'spent', 'balance'] as const) {
      const mean = closed.reduce((s, o) => s + cents(o[k]), 0) / closed.length
      expect(Math.abs(cents(data.averages[k]) - mean)).toBeLessThanOrEqual(1)
    }
  })

  it('lists history months oldest first, with Food and Rent rows and at least one missing cell', () => {
    const months = data.history.months
    expect(months).toEqual([...months].sort())
    expect(data.history.rows.map((r) => r.category)).toEqual(expect.arrayContaining(['Food', 'Rent']))
    expect(data.history.rows.some((r) => r.cells.length < months.length)).toBe(true)
  })
})

// MF-15: meta.json carries category_colours for 9 of the 10 mock categories (Kids has none).
describe('meta.json category_colours', () => {
  const colours = ((metaMock as unknown as { category_colours?: Record<string, string> }).category_colours ?? {})
  const names = (categoriesMock as { categories: { category: string }[] }).categories.map((c) => c.category)

  it('has only keys that are mock categories', () => {
    expect(Object.keys(colours).length).toBeGreaterThan(0)
    for (const k of Object.keys(colours)) expect(names).toContain(k)
  })

  it('has only six-digit hex values', () => {
    expect(Object.keys(colours).length).toBeGreaterThan(0)
    for (const v of Object.values(colours)) expect(v).toMatch(/^#[0-9a-f]{6}$/i)
  })

  it('has 9 entries and no colour for Kids', () => {
    expect(Object.keys(colours)).toHaveLength(9)
    expect(colours).not.toHaveProperty('Kids')
  })
})
