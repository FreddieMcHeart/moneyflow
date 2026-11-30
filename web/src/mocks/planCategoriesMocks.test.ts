import { describe, expect, it } from 'vitest'

interface Cell {
  month: string
  amount: string
}
interface PlanMock {
  months: string[]
  categories: { category: string; cells: Cell[]; subcategories: { subcategory: string | null; cells: Cell[] }[] }[]
  total: Cell[]
}
interface CatMock {
  month: string
  categories: {
    category: string
    subcategory_count: number
    spent: string
    plan: string
    count: number
    subcategories: { subcategory: string | null; spent: string; plan: string; count: number }[]
  }[]
}

const planFiles = import.meta.glob('./plan*.json', { eager: true, import: 'default' }) as Record<string, PlanMock>
const catFiles = import.meta.glob('./categories*.json', { eager: true, import: 'default' }) as Record<string, CatMock>

const planNames = ['./plan.json', './plan.USD.json', './plan.ALL.json']
const catNames = ['./categories.json', './categories.USD.json', './categories.ALL.json']

describe('plan mock files', () => {
  it('has the three expected files', () => {
    expect(Object.keys(planFiles).sort()).toEqual([...planNames].sort())
  })

  it.each(planNames)('%s has the API shape and complete cells', (name) => {
    const data = planFiles[name]
    expect(data).toBeDefined()
    expect(Array.isArray(data.months)).toBe(true)
    for (const m of data.months) expect(typeof m).toBe('string')
    expect(data.categories.length).toBeGreaterThan(0)
    expect(Array.isArray(data.total)).toBe(true)
    const covers = (cells: Cell[]) => {
      for (const c of cells) {
        expect(typeof c.month).toBe('string')
        expect(typeof c.amount).toBe('string')
      }
      expect(cells.map((c) => c.month)).toEqual(data.months)
    }
    covers(data.total)
    for (const cat of data.categories) {
      expect(typeof cat.category).toBe('string')
      covers(cat.cells)
      for (const sub of cat.subcategories) covers(sub.cells)
    }
  })
})

describe('categories mock files', () => {
  it('has the three expected files', () => {
    expect(Object.keys(catFiles).sort()).toEqual([...catNames].sort())
  })

  it.each(catNames)('%s has the API shape, matching counts and sorted names', (name) => {
    const data = catFiles[name]
    expect(data).toBeDefined()
    expect(typeof data.month).toBe('string')
    expect(data.categories.length).toBeGreaterThan(0)
    for (const c of data.categories) {
      expect(typeof c.category).toBe('string')
      expect(c.subcategory_count).toBe(c.subcategories.length)
      expect(typeof c.spent).toBe('string')
      expect(typeof c.plan).toBe('string')
      expect(typeof c.count).toBe('number')
      for (const s of c.subcategories) {
        expect(s.subcategory === null || typeof s.subcategory === 'string').toBe(true)
        expect(typeof s.spent).toBe('string')
        expect(typeof s.plan).toBe('string')
        expect(typeof s.count).toBe('number')
      }
    }
    const names = data.categories.map((c) => c.category)
    expect(names).toEqual([...names].sort())
  })

  it('has a null subcategory in at least one file', () => {
    const any = Object.values(catFiles).some((d) =>
      d.categories.some((c) => c.subcategories.some((s) => s.subcategory === null)),
    )
    expect(any).toBe(true)
  })
})
