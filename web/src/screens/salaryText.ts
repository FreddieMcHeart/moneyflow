import type { Salary, SalaryEffect } from '../api'
import { dayMonth } from '../format'

const NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const WAITS = 'The salary waits for a month again'

// "2099-02" or an ISO date -> "February"
const monthName = (month: string): string => NAMES[Number(month.slice(5, 7)) - 1] ?? ''

export const monthYear = (month: string): string => monthName(month) + ' ' + month.slice(0, 4)

const moves = (n: number, many: string): string =>
  n === 1 ? '1 transaction moves ' + many : n + ' transactions move ' + many

const changes = (n: number): string =>
  n === 1 ? '1 transaction changes its month' : n + ' transactions change their month'

export function effectLines(salary: Salary, effect: SalaryEffect): string[] {
  const { month, start, month_start: first, previous, moved, counted_month: counted } = effect
  const name = monthName(month)
  const answered = salary.month === month && salary.start !== null && start !== null
  const later = answered && start > (salary.start as string)
  const earlier = answered && start < (salary.start as string)
  const lines: string[] = []
  if (counted !== null && counted !== month) lines.push(`The money is counted in ${monthName(counted)}, by its day`)
  if (effect.start_changes) {
    const not = later ? `, not on ${dayMonth(salary.start as string)}` : ''
    lines.push(`${name} starts on ${dayMonth(first as string)}${not}`)
    if (previous.month && previous.end) lines.push(`${monthName(previous.month)} ends on ${dayMonth(previous.end)}`)
  } else {
    lines.push(`${name} keeps its start, ${dayMonth(first as string)}`)
  }
  if (moved === 0) lines.push('No other transactions move')
  else if (effect.start_changes && (salary.month === null || earlier)) {
    lines.push(moves(moved, previous.month ? `from ${monthName(previous.month)} to ${name}` : `to ${name}`))
  } else if (effect.start_changes && later && previous.month) {
    lines.push(moves(moved, `back to ${monthName(previous.month)}`))
  } else lines.push(changes(moved))
  return lines
}

export function removalLines(salary: Salary, effect: SalaryEffect): string[] {
  const { month_start: first, previous, moved } = effect
  const name = monthName(effect.month)
  const before = previous.month ? monthName(previous.month) : null
  let fate: string
  if (first === null) fate = before ? `${name} goes away, ${before} goes on` : `${name} goes away`
  else if (effect.start_changes) fate = `${name} starts on ${dayMonth(first)}, not on ${dayMonth(salary.start as string)}`
  else fate = `${name} keeps its start, ${dayMonth(first)}`
  const count =
    moved === 0 ? 'No other transactions move' : first === null && before ? moves(moved, `back to ${before}`) : changes(moved)
  return [WAITS, fate, count]
}

export function savedText(effect: SalaryEffect): string {
  return effect.start === null ? WAITS : `${monthName(effect.month)}, from ${dayMonth(effect.start)}`
}
