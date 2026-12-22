import type { Day, Moment } from '@/api/types'

const INDIA = 'Asia/Kolkata'
export const DAY_MS = 86_400_000

const formatter = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-GB', { timeZone: INDIA, ...options })

const short = formatter({ day: 'numeric', month: 'short' })
const long = formatter({ day: 'numeric', month: 'long' })
const weekday = formatter({ weekday: 'long', day: 'numeric', month: 'long' })
const weekdayShort = formatter({ weekday: 'short', day: 'numeric', month: 'short' })
const time = formatter({ hour: '2-digit', minute: '2-digit' })
const iso = new Intl.DateTimeFormat('en-CA', { timeZone: INDIA })

/** A plain date is a day in India, not midnight in London. */
const toDate = (value: Day | Moment | number) =>
  typeof value === 'string' && value.length === 10 ? new Date(`${value}T12:00:00+05:30`) : new Date(value)

/** 22 Dec */
export const formatDate = (value: Day | Moment | number) => short.format(toDate(value))
/** 22 December */
export const formatLongDate = (value: Day | Moment | number) => long.format(toDate(value))
/** Tuesday 22 December */
export const formatWeekday = (value: Day | Moment | number) => weekday.format(toDate(value)).replace(',', '')
/** Tue 22 Dec */
export const formatWeekdayShort = (value: Day | Moment | number) => weekdayShort.format(toDate(value)).replace(',', '')
/** 14:05 */
export const formatTime = (value: Moment | number) => time.format(toDate(value))
/** 2026-12-22 */
export const toDay = (value: Moment | number): Day => iso.format(toDate(value))

export const daysBetween = (from: Day | number, to: Day | number) =>
  Math.round((toDate(typeof to === 'number' ? toDay(to) : to).getTime() - toDate(typeof from === 'number' ? toDay(from) : from).getTime()) / DAY_MS)

/** in 2 days, in 5 hours, now */
export function formatAhead(ms: number) {
  if (ms <= 0) return 'now'
  const hours = ms / 3_600_000
  if (hours < 1) return 'within the hour'
  if (hours < 24) return `in ${Math.round(hours)} ${Math.round(hours) === 1 ? 'hour' : 'hours'}`
  const days = Math.round(hours / 24)
  return `in ${days} ${days === 1 ? 'day' : 'days'}`
}

/** The last day of the month a moment falls in, in India. */
export function endOfMonth(value: Moment | number): Day {
  const [year = 0, month = 1] = toDay(value).split('-').map(Number)
  return new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10)
}

export const hourOfDay = (value: Moment | number) => Number(formatTime(value).slice(0, 2))
