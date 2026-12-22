import { describe, expect, it } from 'vitest'
import { daysBetween, formatAhead, formatDate, toDay } from './dates'
import { businessTime } from './clock'

const clock = { anchor_real: '2026-12-24T10:00:00Z', anchor_business: '2026-12-22T04:00:00Z', seconds_per_day: 60, paused: false }
const at = (iso: string) => Date.parse(iso)

describe('the agent’s clock', () => {
  it('fits a week into seven minutes', () => {
    expect(businessTime(clock, at('2026-12-24T10:07:00Z'))).toBe(at('2026-12-29T04:00:00Z'))
  })
  it('stands still while paused', () => {
    expect(businessTime({ ...clock, paused: true }, at('2026-12-24T12:00:00Z'))).toBe(at(clock.anchor_business))
  })
})

describe('dates', () => {
  it('are days in India, not in London', () => {
    expect(toDay('2026-12-22T19:00:00Z')).toBe('2026-12-23')
    expect(formatDate('2026-12-30')).toBe('30 Dec')
    expect(daysBetween('2026-11-30', at('2026-12-21T20:00:00Z'))).toBe(22)
  })
  it('say how long is left', () => {
    expect(formatAhead(-5)).toBe('now')
    expect(formatAhead(30 * 60_000)).toBe('within the hour')
    expect(formatAhead(3_600_000)).toBe('in 1 hour')
    expect(formatAhead(3 * 86_400_000)).toBe('in 3 days')
  })
})
