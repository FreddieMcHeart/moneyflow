import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { CycleScreen, PieSlice } from '../api'
import cycleUah from '../mocks/cycle.json'
import { DonutPanel } from './cyclePanels'

// R is not exported from cyclePanels.tsx; this is the value it uses (const R = 60 in a 160 viewBox, MF-29/T6 pass 3; was 15.915 in 42)
const R = 60
const C = 80
const TOL = 0.01

function renderPie(pie: PieSlice[]) {
  const data = { ...(cycleUah as unknown as CycleScreen), pie }
  const { container } = render(<QueryClientProvider client={new QueryClient()}><DonutPanel data={data} view="UAH" /></QueryClientProvider>)
  return container
}

function slices(container: HTMLElement): Element[] {
  return Array.from(container.querySelectorAll('.donut-slice'))
}

function point(angleTurns: number): [number, number] {
  const a = angleTurns * 2 * Math.PI
  return [C + R * Math.sin(a), C - R * Math.cos(a)]
}

function parseArc(d: string) {
  const nums = (d.match(/-?\d*\.?\d+(?:e-?\d+)?/g) ?? []).map(Number)
  // M x y A rx ry rot large sweep x2 y2
  return {
    start: [nums[0], nums[1]] as [number, number],
    large: nums[5],
    sweep: nums[6],
    end: [nums[7], nums[8]] as [number, number],
    arcCount: (d.match(/A/gi) ?? []).length,
  }
}

function close(a: [number, number], b: [number, number]) {
  expect(Math.abs(a[0] - b[0])).toBeLessThan(TOL)
  expect(Math.abs(a[1] - b[1])).toBeLessThan(TOL)
}

describe('DonutPanel geometry', () => {
  it('draws two 67/33 slices as <path> arcs from the top, clockwise', () => {
    const c = renderPie([
      { label: 'Food', spent: '200.00', share_pct: 67 },
      { label: 'Rent', spent: '100.00', share_pct: 33 },
    ])
    const els = slices(c)
    expect(els).toHaveLength(2)
    for (const el of els) expect(el.tagName.toLowerCase()).toBe('path')
    expect(c.querySelectorAll('[stroke-dasharray]')).toHaveLength(0)

    const a = parseArc(els[0]!.getAttribute('d') ?? '')
    close(a.start, [C, C - R])
    close(a.end, point(0.67))
    expect(a.large).toBe(1)
    expect(a.sweep).toBe(1)

    const b = parseArc(els[1]!.getAttribute('d') ?? '')
    close(b.start, point(0.67))
    close(b.end, [C, C - R])
    expect(b.large).toBe(0)
    expect(b.sweep).toBe(1)
  })

  it('still draws a full ring for a single 100% slice', () => {
    const c = renderPie([{ label: 'Food', spent: '300.00', share_pct: 100 }])
    const els = slices(c)
    expect(els).toHaveLength(1)
    const el = els[0]!
    const tag = el.tagName.toLowerCase()
    const full =
      (tag === 'circle' && !el.hasAttribute('stroke-dasharray')) ||
      (tag === 'path' && parseArc(el.getAttribute('d') ?? '').arcCount === 2)
    expect(full).toBe(true)
    expect(c.querySelectorAll('[stroke-dasharray]')).toHaveLength(0)
  })

  it('draws nothing for a 0% slice', () => {
    const c = renderPie([
      { label: 'Food', spent: '300.00', share_pct: 100 },
      { label: 'Rent', spent: '0.00', share_pct: 0 },
    ])
    expect(slices(c)).toHaveLength(1)
  })
})
