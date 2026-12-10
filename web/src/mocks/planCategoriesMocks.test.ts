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
  categories: { category: string; subcategories: (string | null)[] }[]
}

const planFiles = import.meta.glob('./plan*.json', { eager: true, import: 'default' }) as Record<string, PlanMock>
const catFiles = import.meta.glob('./categories*.json', { eager: true, import: 'default' }) as Record<string, CatMock>

const planNames = ['./plan.json', './plan.USD.json', './plan.ALL.json']
const catNames = ['./categories.json']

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
  it('has the one expected file', () => {
    expect(Object.keys(catFiles).sort()).toEqual([...catNames].sort())
  })

  it('has the API shape: categories with subcategory names only, no month and no money, sorted names', () => {
    const data = catFiles['./categories.json']
    expect(data).toBeDefined()
    expect(Object.keys(data)).toEqual(['categories'])
    expect(data.categories.length).toBeGreaterThan(0)
    for (const c of data.categories) {
      expect(Object.keys(c).sort()).toEqual(['category', 'subcategories'])
      expect(typeof c.category).toBe('string')
      for (const s of c.subcategories) expect(s === null || typeof s === 'string').toBe(true)
    }
    const names = data.categories.map((c) => c.category)
    expect(names).toEqual([...names].sort())
  })

  it('has a null subcategory in at least one category', () => {
    const data = catFiles['./categories.json']
    expect(data.categories.some((c) => c.subcategories.includes(null))).toBe(true)
  })
})
