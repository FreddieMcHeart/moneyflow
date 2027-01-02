import type { Salary, SalaryEffect } from '../api'
import { dayMonth } from '../format'
import { texts } from '../i18n'

// "2099-02" or an ISO date -> 2
const monthNumber = (month: string): number => Number(month.slice(5, 7))

export const monthYear = (month: string): string => texts().salary.monthYear(monthNumber(month), month.slice(0, 4))

export function effectLines(salary: Salary, effect: SalaryEffect): string[] {
  const t = texts().salary
  const { month, start, month_start: first, previous, moved, counted_month: counted } = effect
  const to = monthNumber(month)
  const answered = salary.month === month && salary.start !== null && start !== null
  const later = answered && start > (salary.start as string)
  const earlier = answered && start < (salary.start as string)
  const lines: string[] = []
  if (counted !== null && counted !== month) lines.push(t.countedIn(monthNumber(counted)))
  if (effect.start_changes) {
    const day = dayMonth(first as string)
    lines.push(later ? t.startsNotOn(to, day, dayMonth(salary.start as string)) : t.starts(to, day))
    if (previous.month && previous.end) lines.push(t.ends(monthNumber(previous.month), dayMonth(previous.end)))
  } else {
    lines.push(t.keepsStart(to, dayMonth(first as string)))
  }
  if (moved === 0) lines.push(t.noneMove)
  else if (effect.start_changes && (salary.month === null || earlier)) {
    lines.push(previous.month ? t.movesFromTo(moved, monthNumber(previous.month), to) : t.movesTo(moved, to))
  } else if (effect.start_changes && later && previous.month) {
    lines.push(t.movesBack(moved, monthNumber(previous.month)))
  } else lines.push(t.changeMonth(moved))
  return lines
}

export function removalLines(salary: Salary, effect: SalaryEffect): string[] {
  const t = texts().salary
  const { month_start: first, previous, moved } = effect
  const month = monthNumber(effect.month)
  const before = previous.month ? monthNumber(previous.month) : null
  let fate: string
  if (first === null) fate = before === null ? t.goesAway(month) : t.goesAwayGoesOn(month, before)
  else if (effect.start_changes) fate = t.startsNotOn(month, dayMonth(first), dayMonth(salary.start as string))
  else fate = t.keepsStart(month, dayMonth(first))
  const count =
    moved === 0 ? t.noneMove : first === null && before !== null ? t.movesBack(moved, before) : t.changeMonth(moved)
  return [t.waits, fate, count]
}

export function savedText(effect: SalaryEffect): string {
  const t = texts().salary
  return effect.start === null ? t.waits : t.savedFrom(monthNumber(effect.month), dayMonth(effect.start))
}
