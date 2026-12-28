export type View = 'UAH' | 'USD' | 'ALL'

const NNBSP = String.fromCodePoint(0x202f)
const MINUS = String.fromCodePoint(0x2212)

export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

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

export const isZero = (value: string): boolean => /^-?0+(\.0+)?$/.test(value)

export const isNegative = (value: string): boolean => value.startsWith('-') && !isZero(value)

// Exact amount: thousands grouped, always two decimals (account balances and transfers must not drop ".00").
function exact(value: string): { sign: string; body: string } {
  const negative = value.startsWith('-')
  const [int = '0', frac = ''] = value.replace(/^[-+]/, '').split('.')
  const body = group(int.replace(/^0+(?=\d)/, '') || '0') + '.' + (frac + '00').slice(0, 2)
  return { sign: negative && !/^[0.]*$/.test(body) ? MINUS : '', body }
}

// Whole kopecks from the string's digits: money arithmetic never goes through a float.
export function toKopecks(value: string): number {
  const [int = '0', frac = ''] = value.replace('-', '').split('.')
  const k = Number(int) * 100 + Number((frac + '00').slice(0, 2))
  return value.startsWith('-') ? -k : k
}

// An amount as typed or pasted, for the server: no spaces (the app itself prints a narrow one), a dot for the decimals.
export const typedAmount = (text: string): string => text.replace(/\s/g, '').replace(',', '.')

export function fromKopecks(k: number): string {
  const a = Math.abs(k)
  return (k < 0 ? '-' : '') + Math.floor(a / 100) + '.' + String(a % 100).padStart(2, '0')
}

// The exact amount with no currency sign.
export function plain(value: string): string {
  const { sign, body } = exact(value)
  return sign + body
}

export function balance(value: string, currency: string): string {
  const { sign, body } = exact(value)
  if (currency === 'USD') return sign + '$' + body
  return sign + body + ' ' + (currency === 'UAH' ? String.fromCodePoint(0x20b4) : currency)
}

export function uahExact(value: string): string {
  return balance(value, 'UAH')
}

export function usd(value: string): string {
  return render(value, 'usd', false)
}

export function signed(value: string, view: View): string {
  return render(value, view === 'USD' ? 'usd' : 'uah', true)
}

// Rounds a decimal string to an integer string, half away from zero, digits only.
function roundWhole(value: string): string {
  const negative = value.startsWith('-')
  const [int = '0', frac = ''] = value.replace(/^[-+]/, '').split('.')
  const digits = (int.replace(/^0+(?=\d)/, '') || '0').split('')
  if (frac.startsWith('5') || /^[6-9]/.test(frac)) {
    let i = digits.length - 1
    while (i >= 0 && digits[i] === '9') digits[i--] = '0'
    if (i < 0) digits.unshift('1')
    else digits[i] = '123456789'['012345678'.indexOf(digits[i])]
  }
  const out = digits.join('')
  return negative && /[1-9]/.test(out) ? '-' + out : out
}

export function money(value: string, view: View, opts?: { whole?: boolean }): string {
  const v = opts?.whole ? roundWhole(value) : value
  return view === 'USD' ? usd(v) : uah(v)
}

export function approx(text: string): string {
  return String.fromCodePoint(0x2248) + ' ' + text
}

// ISO date "YYYY-MM-DD" -> "10 Nov", read from the string so no timezone applies.
export function dayMonth(iso: string): string {
  const [, m = '1', d = '1'] = iso.split('-');
  return Number(d) + ' ' + (MONTHS[Number(m) - 1] ?? '');
}

// A planned sum: the All view converts, so it reads as approximate.
export function planText(value: string, view: View): string {
  const text = money(value, view);
  return view === 'ALL' ? approx(text) : text;
}
