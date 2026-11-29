import { describe, expect, it } from 'vitest'
import cycleAll from './cycle.ALL.json'
import cycleUah from './cycle.json'
import cycleUsd from './cycle.USD.json'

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
