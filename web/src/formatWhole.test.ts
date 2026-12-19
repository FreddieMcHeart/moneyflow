import { describe, expect, it } from 'vitest'
import { money } from './format'

const MINUS = String.fromCodePoint(0x2212)
const W = { whole: true }

describe('money(..., { whole: true })', () => {
  it('299999.99 carries into a new digit and group: same as 300000', () => {
    expect(money('299999.99', 'UAH', W)).toBe(money('300000', 'UAH'))
  })
  it('999.50 rounds up to 1000 (carry adds a digit and a group)', () => {
    expect(money('999.50', 'UAH', W)).toBe(money('1000', 'UAH'))
  })
  it('307.50 rounds half up to 308', () => {
    expect(money('307.50', 'UAH', W)).toBe(money('308', 'UAH'))
  })
  it('307.49 rounds down to 307', () => {
    expect(money('307.49', 'UAH', W)).toBe(money('307', 'UAH'))
  })
  it('0.49 rounds to 0', () => {
    expect(money('0.49', 'UAH', W)).toBe(money('0', 'UAH'))
  })
  it('0.50 rounds to 1', () => {
    expect(money('0.50', 'UAH', W)).toBe(money('1', 'UAH'))
  })
  it('no decimals: 307 stays 307', () => {
    expect(money('307', 'UAH', W)).toBe(money('307', 'UAH'))
    expect(money('307', 'UAH', W)).not.toContain('.')
  })
  it('one decimal: 307.5 rounds to 308', () => {
    expect(money('307.5', 'UAH', W)).toBe(money('308', 'UAH'))
  })
  it('-307.50 rounds half away from zero to minus 308', () => {
    const out = money('-307.50', 'UAH', W)
    expect(out).toBe(money('-308', 'UAH'))
    expect(out.startsWith(MINUS)).toBe(true)
  })
  it('-0.49 rounds to 0 with no minus sign', () => {
    const out = money('-0.49', 'UAH', W)
    expect(out).toBe(money('0', 'UAH'))
    expect(out).not.toContain(MINUS)
  })
  it('USD view: 307.50 whole equals 308', () => {
    expect(money('307.50', 'USD', W)).toBe(money('308', 'USD'))
  })
  it('pin: without opts the output is unchanged', () => {
    expect(money('307.50', 'UAH')).toBe('307.50 ' + String.fromCodePoint(0x20b4))
    expect(money('299999.99', 'USD')).toBe('$299' + String.fromCodePoint(0x202f) + '999.99')
  })
})
