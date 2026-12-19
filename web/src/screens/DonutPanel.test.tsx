import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { CycleScreen, PieSlice } from '../api'
import cycleUah from '../mocks/cycle.json'
import { money } from '../format'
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
  afterEach(() => {
    document.documentElement.style.removeProperty('--donut-gap')
  })

  function setGap(v: string) {
    document.documentElement.style.setProperty('--donut-gap', v)
  }
  function angEq(a: number, b: number) {
    return Math.abs(((a - b + 540) % 360) - 180)
  }

  it('draws two 67/33 slices (gap 4) as <path> arcs from the top, clockwise', () => {
    setGap('4')
    const c = renderPie([
      { label: 'Food', spent: '200.00', share_pct: 67 },
      { label: 'Rent', spent: '100.00', share_pct: 33 },
    ])
    const els = slices(c)
    expect(els).toHaveLength(2)
    for (const el of els) expect(el.tagName.toLowerCase()).toBe('path')
    expect(c.querySelectorAll('[stroke-dasharray]')).toHaveLength(0)

    const a = parseArc(els[0]!.getAttribute('d') ?? '')
    close(a.start, point(2.0 / 360))
    close(a.end, point(239.2 / 360))
    expect(a.large).toBe(1)
    expect(a.sweep).toBe(1)

    const b = parseArc(els[1]!.getAttribute('d') ?? '')
    close(b.start, point(243.2 / 360))
    close(b.end, point(358.0 / 360))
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

  // MF-32/T3 (red): spec section 6 rule 6. Angles in degrees from the top, clockwise. t = min(0.6, span / 4).
  function angleOf(p: [number, number]): number {
    const deg = (Math.atan2(p[0] - C, C - p[1]) * 180) / Math.PI
    return (deg + 360) % 360
  }
  function span(el: Element) {
    const a = parseArc(el.getAttribute('d') ?? '')
    return { s: angleOf(a.start), e: angleOf(a.end), large: a.large, sweep: a.sweep }
  }
  const ANG = 0.02

  it('gap 4 trims two 67/33 slices so neighbours are 4 deg apart', () => {
    setGap('4')
    const els = slices(renderPie([
      { label: 'Food', spent: '200.00', share_pct: 67 },
      { label: 'Rent', spent: '100.00', share_pct: 33 },
    ]))
    const a = span(els[0]!)
    const b = span(els[1]!)
    expect(Math.abs(a.s - 2.0)).toBeLessThan(ANG)
    expect(Math.abs(a.e - 239.2)).toBeLessThan(ANG)
    expect(Math.abs(b.s - 243.2)).toBeLessThan(ANG)
    expect(Math.abs(b.e - 358.0)).toBeLessThan(ANG)
  })

  it('gap 4, 50.2/49.8: arc 1 spans 176.72 deg, large-arc flag 0', () => {
    setGap('4')
    const els = slices(renderPie([
      { label: 'Food', spent: '201.00', share_pct: 50.2 },
      { label: 'Rent', spent: '199.00', share_pct: 49.8 },
    ]))
    const a = span(els[0]!)
    expect(Math.abs(a.e - a.s - 176.72)).toBeLessThan(ANG)
    expect(a.large).toBe(0)
  })

  it('gap 4, 99.5/0.5: the 1.8 deg slice is trimmed by 0.45 deg at each end to 0.9 deg, forward, never inside out', () => {
    setGap('4')
    const els = slices(renderPie([
      { label: 'Food', spent: '995.00', share_pct: 99.5 },
      { label: 'Rent', spent: '5.00', share_pct: 0.5 },
    ]))
    expect(els).toHaveLength(2)
    const b = span(els[1]!)
    expect(Math.abs(b.e - b.s - 0.9)).toBeLessThan(ANG)
    expect(b.sweep).toBe(1)
    expect(b.large).toBe(0)
  })

  it('100 + a 0% slice: one full ring, no trim', () => {
    const els = slices(renderPie([
      { label: 'Food', spent: '300.00', share_pct: 100 },
      { label: 'Rent', spent: '0.00', share_pct: 0 },
    ]))
    expect(els).toHaveLength(1)
    const d = els[0]!.getAttribute('d') ?? ''
    expect(parseArc(d).arcCount).toBe(2)
    const nums = (d.match(/-?\d*\.?\d+(?:e-?\d+)?/g) ?? []).map(Number)
    close([nums[0]!, nums[1]!], [C, C - R])
  })

  it('one 100% slice keeps the untrimmed full ring starting at the top', () => {
    const els = slices(renderPie([{ label: 'Food', spent: '300.00', share_pct: 100 }]))
    const d = els[0]!.getAttribute('d') ?? ''
    expect(parseArc(d).arcCount).toBe(2)
    close(parseArc(d).start, [C, C - R])
  })

  it('gap comes from --donut-gap: 6 puts 67/33 neighbours 6 deg apart', () => {
    setGap('6')
    const els = slices(renderPie([
      { label: 'Food', spent: '200.00', share_pct: 67 },
      { label: 'Rent', spent: '100.00', share_pct: 33 },
    ]))
    const a = span(els[0]!)
    const b = span(els[1]!)
    expect(angEq(a.s, 3.0)).toBeLessThan(ANG)
    expect(angEq(a.e, 238.2)).toBeLessThan(ANG)
    expect(angEq(b.s, 244.2)).toBeLessThan(ANG)
    expect(angEq(b.e, 357.0)).toBeLessThan(ANG)
  })

  it("'4deg' parses like 4", () => {
    setGap('4deg')
    const els = slices(renderPie([
      { label: 'Food', spent: '200.00', share_pct: 67 },
      { label: 'Rent', spent: '100.00', share_pct: 33 },
    ]))
    const a = span(els[0]!)
    const b = span(els[1]!)
    expect(angEq(a.s, 2.0)).toBeLessThan(ANG)
    expect(angEq(a.e, 239.2)).toBeLessThan(ANG)
    expect(angEq(b.s, 243.2)).toBeLessThan(ANG)
    expect(angEq(b.e, 358.0)).toBeLessThan(ANG)
  })

  it('no --donut-gap: slices touch, no trim', () => {
    const els = slices(renderPie([
      { label: 'Food', spent: '200.00', share_pct: 67 },
      { label: 'Rent', spent: '100.00', share_pct: 33 },
    ]))
    const a = span(els[0]!)
    const b = span(els[1]!)
    expect(angEq(a.s, 0)).toBeLessThan(ANG)
    expect(angEq(a.e, 241.2)).toBeLessThan(ANG)
    expect(angEq(b.s, 241.2)).toBeLessThan(ANG)
    expect(angEq(b.e, 0)).toBeLessThan(ANG)
  })

  it('centre total shows whole hryvnias while title and aria-label keep the exact amount', () => {
    const data = { ...(cycleUah as unknown as CycleScreen), stats: { ...(cycleUah as unknown as CycleScreen).stats, spent: '299999.99' } }
    const { container } = render(<QueryClientProvider client={new QueryClient()}><DonutPanel data={data} view="UAH" /></QueryClientProvider>)
    const total = container.querySelector('.donut-total')!
    expect(total.textContent).toBe(money('300000', 'UAH'))
  })

  it('centre total has role img so screen readers use its aria-label', () => {
    const data = { ...(cycleUah as unknown as CycleScreen), stats: { ...(cycleUah as unknown as CycleScreen).stats, spent: '299999.99' } }
    const { container } = render(<QueryClientProvider client={new QueryClient()}><DonutPanel data={data} view="UAH" /></QueryClientProvider>)
    expect(container.querySelector('.donut-total')!.getAttribute('role')).toBe('img')
  })

  it('centre total keeps the exact amount in its title and aria-label', () => {
    const data = { ...(cycleUah as unknown as CycleScreen), stats: { ...(cycleUah as unknown as CycleScreen).stats, spent: '299999.99' } }
    const { container } = render(<QueryClientProvider client={new QueryClient()}><DonutPanel data={data} view="UAH" /></QueryClientProvider>)
    const total = container.querySelector('.donut-total')!
    expect(total.getAttribute('title')).toBe(money('299999.99', 'UAH'))
    expect(total.getAttribute('aria-label')).toBe(money('299999.99', 'UAH'))
  })

  it("the centre total is one element with class donut-total holding the amount, and 'spent' is a separate .small", () => {
    const c = renderPie([
      { label: 'Food', spent: '200.00', share_pct: 67 },
      { label: 'Rent', spent: '100.00', share_pct: 33 },
    ])
    const total = c.querySelector('.donut-hole .donut-total')
    expect(total).not.toBeNull()
    const text = total!.textContent ?? ''
    const stats = (cycleUah as unknown as CycleScreen).stats
    expect(text).toContain(money(stats.spent, 'UAH', { whole: true }))
    expect(text).not.toContain('spent')
    const small = c.querySelector('.donut-hole .small')
    expect(small).not.toBeNull()
    expect(small!.textContent).toBe('spent')
    expect(total!.contains(small!)).toBe(false)
  })
})
