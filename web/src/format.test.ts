import { afterEach, describe, expect, it, vi } from 'vitest'
import { approx, balance, baseCurrency, money, parseView, plain, planText, setBaseCurrency, signed, uah, uahExact, usd } from './format'

const NNBSP = '\u202F'
const MINUS = '\u2212'

describe('uah', () => {
  it('groups thousands with U+202F and puts a plain space before the sign', () => {
    expect(uah('46830.00')).toBe('46' + NNBSP + '830 ₴')
  })
  it('shows decimals only when non-zero', () => {
    expect(uah('120.50')).toBe('120.50 ₴')
    expect(uah('120.00')).toBe('120 ₴')
  })
  it('does not group values below 1000', () => {
    expect(uah('999.00')).toBe('999 ₴')
  })
  it('groups millions', () => {
    expect(uah('1234567.00')).toBe('1' + NNBSP + '234' + NNBSP + '567 ₴')
  })
  it('formats negative values with U+2212', () => {
    expect(uah('-46830.00')).toBe(MINUS + '46' + NNBSP + '830 ₴')
  })
  it('formats zero', () => {
    expect(uah('0.00')).toBe('0 ₴')
  })
})

describe('usd', () => {
  it('puts $ first and groups thousands with U+202F', () => {
    expect(usd('1240.00')).toBe('$1' + NNBSP + '240')
  })
  it('shows decimals only when non-zero', () => {
    expect(usd('12.50')).toBe('$12.50')
  })
  it('formats negative values with U+2212 before the $', () => {
    expect(usd('-1240.00')).toBe(MINUS + '$1' + NNBSP + '240')
  })
})

describe('signed', () => {
  it('uses + for positive values', () => {
    expect(signed('120.50', 'UAH')).toBe('+120.50 ₴')
  })
  it('uses U+2212 for negative values', () => {
    expect(signed('-120.50', 'UAH')).toBe(MINUS + '120.50 ₴')
  })
  it('uses $ in the USD view', () => {
    expect(signed('-1240.00', 'USD')).toBe(MINUS + '$1' + NNBSP + '240')
    expect(signed('1240.00', 'USD')).toBe('+$1' + NNBSP + '240')
  })
})

describe('money', () => {
  it('picks ₴ for UAH', () => {
    expect(money('46830.00', 'UAH')).toBe('46' + NNBSP + '830 ₴')
  })
  it('picks ₴ for ALL', () => {
    expect(money('46830.00', 'ALL')).toBe('46' + NNBSP + '830 ₴')
  })
  it('picks $ for USD', () => {
    expect(money('1240.00', 'USD')).toBe('$1' + NNBSP + '240')
  })
})

describe('approx', () => {
  it('prefixes with ≈ and a space', () => {
    expect(approx('46' + NNBSP + '830 ₴')).toBe('≈ 46' + NNBSP + '830 ₴')
  })
})

describe('balance (MF-39/T3)', () => {
  it('UAH: groups with U+202F, always two decimals, plain space before the sign', () => {
    expect(balance('12500.00', 'UAH')).toBe('12' + NNBSP + '500.00 ₴')
    expect(balance('5', 'UAH')).toBe('5.00 ₴')
    expect(balance('120.5', 'UAH')).toBe('120.50 ₴')
  })
  it('UAH: a negative value has U+2212', () => {
    expect(balance('-3200.00', 'UAH')).toBe(MINUS + '3' + NNBSP + '200.00 ₴')
  })
  it('USD: $ first, always two decimals', () => {
    expect(balance('985.00', 'USD')).toBe('$985.00')
    expect(balance('1200', 'USD')).toBe('$1' + NNBSP + '200.00')
  })
  it('USD: U+2212 goes before the $', () => {
    expect(balance('-985.00', 'USD')).toBe(MINUS + '$985.00')
  })
  it('another currency: its sign after the number', () => {
    expect(balance('12500', 'EUR')).toBe('12' + NNBSP + '500.00 €')
    expect(balance('-12500.00', 'EUR')).toBe(MINUS + '12' + NNBSP + '500.00 €')
  })
  it('zero never has a minus', () => {
    expect(balance('-0.00', 'UAH')).toBe('0.00 ₴')
    expect(balance('-0.00', 'USD')).toBe('$0.00')
    expect(balance('-0', 'EUR')).toBe('0.00 €')
  })
})

describe('plain', () => {
  it('t3: the exact amount with no currency sign, U+202F between thousands', () => {
    expect(plain('25000.00')).toBe('25' + NNBSP + '000.00')
  })
})

// MF-50/T5 A3, A4: the base currency.
describe('base currency (MF-50/T5)', () => {
  afterEach(() => {
    setBaseCurrency('UAH')
    localStorage.clear()
  })

  it('is UAH until told', () => {
    expect(baseCurrency()).toBe('UAH')
  })
  it('is the code it was given', () => {
    setBaseCurrency('EUR')
    expect(baseCurrency()).toBe('EUR')
  })
  it('is kept in localStorage mf-base-currency', () => {
    setBaseCurrency('EUR')
    expect(localStorage.getItem('mf-base-currency')).toBe('EUR')
  })
  it('is read back from localStorage after a reload', async () => {
    localStorage.setItem('mf-base-currency', 'EUR')
    vi.resetModules()
    const fresh = await import('./format')
    expect(fresh.baseCurrency()).toBe('EUR')
  })

  it('balance: EUR has the sign after the number', () => {
    expect(balance('120.00', 'EUR')).toBe('120.00 €')
  })
  it('balance: GBP has the sign after the number', () => {
    expect(balance('120.00', 'GBP')).toBe('120.00 £')
  })
  it('balance: an unknown code stays as it is', () => {
    expect(balance('120.00', 'XXQ')).toBe('120.00 XXQ')
  })

  it.each([
    ['money UAH view', () => money('120.00', 'UAH'), '120 €'],
    ['money ALL view', () => money('120.00', 'ALL'), '120 €'],
    ['signed ALL view', () => signed('120.00', 'ALL'), '+120 €'],
    ['uah', () => uah('120.00'), '120 €'],
    ['uahExact', () => uahExact('120.00'), '120.00 €'],
  ])('with base EUR, %s shows €', (_name, text, expected) => {
    setBaseCurrency('EUR')
    expect(text()).toBe(expected)
  })
  it('with base EUR, the USD view is still $', () => {
    setBaseCurrency('EUR')
    expect(money('120.00', 'USD')).toBe('$120')
  })
  it('with base USD, money in the ALL view has $ before the number', () => {
    setBaseCurrency('USD')
    expect(money('120.00', 'ALL')).toBe('$120')
  })
  it('with an unknown base, money has the code after the number', () => {
    setBaseCurrency('XXQ')
    expect(money('120.00', 'ALL')).toBe('120 XXQ')
  })

  // A5
  it('with base EUR, planText has no ≈', () => {
    setBaseCurrency('EUR')
    expect(planText('120.00', 'ALL')).toBe('120 €')
  })
  it.each(['USD', 'UAH'])('with base EUR, parseView(%s) is ALL', (raw) => {
    setBaseCurrency('EUR')
    expect(parseView(raw)).toBe('ALL')
  })
  it.each(['USD', 'UAH'])('with base UAH, parseView(%s) keeps it', (raw) => {
    expect(parseView(raw)).toBe(raw)
  })
  it.each([null, 'junk', 'ALL'])('with base UAH, parseView(%s) is ALL', (raw) => {
    expect(parseView(raw)).toBe('ALL')
  })
})
