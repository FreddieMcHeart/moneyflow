export type View = 'UAH' | 'USD' | 'ALL'

const NNBSP = String.fromCodePoint(0x202f)
const MINUS = String.fromCodePoint(0x2212)

interface Parts {
  negative: boolean
  body: string
  zero: boolean
}

function group(int: string): string {
  return int.replace(/\B(?=(\d{3})+$)/g, NNBSP)
}

function split(value: string): Parts {
  const negative = value.startsWith('-')
  const [int = '0', frac = ''] = value.replace(/^[-+]/, '').split('.')
  const hasFraction = /[1-9]/.test(frac)
  const intDigits = int.replace(/^0+(?=\d)/, '')
  const body = group(intDigits) + (hasFraction ? '.' + frac : '')
  const zero = /^0*$/.test(intDigits) && !hasFraction
  return { negative: negative && !zero, body, zero }
}

function render(value: string, symbol: 'uah' | 'usd', plus: boolean): string {
  const p = split(value)
  const sign = p.negative ? MINUS : plus && !p.zero ? '+' : ''
  return symbol === 'usd' ? sign + '$' + p.body : sign + p.body + ' ' + String.fromCodePoint(0x20b4)
}

export function uah(value: string): string {
  return render(value, 'uah', false)
}

export function usd(value: string): string {
  return render(value, 'usd', false)
}

export function signed(value: string, view: View): string {
  return render(value, view === 'USD' ? 'usd' : 'uah', true)
}

export function money(value: string, view: View, _opts?: { whole?: boolean }): string {
  return view === 'USD' ? usd(value) : uah(value)
}

export function approx(text: string): string {
  return String.fromCodePoint(0x2248) + ' ' + text
}
