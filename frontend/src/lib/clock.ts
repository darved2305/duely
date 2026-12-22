import { useSyncExternalStore } from 'react'
import { useOverview } from '@/api/queries'
import type { ClockState } from '@/api/types'
import { DAY_MS } from './dates'

/** Where the agent's clock stands, at a moment of the server's time. */
export function businessTime(clock: ClockState, serverNow: number): number {
  const start = Date.parse(clock.anchor_business)
  if (clock.paused) return start
  return start + ((serverNow - Date.parse(clock.anchor_real)) * DAY_MS) / (clock.seconds_per_day * 1000)
}

/* One timer for the whole page, however many invoices are moving. */
const TICK_MS = 200
let now = Date.now()
const listeners = new Set<() => void>()
let timer: ReturnType<typeof setInterval> | undefined

function subscribe(listener: () => void) {
  listeners.add(listener)
  timer ??= setInterval(() => {
    now = Date.now()
    for (const each of listeners) each()
  }, TICK_MS)
  return () => {
    listeners.delete(listener)
    if (listeners.size === 0) {
      clearInterval(timer)
      timer = undefined
    }
  }
}

/** How far this computer's clock is from the server's. Measured each time the live connection opens. */
let skew = 0
export function setServerTime(serverNow: number) {
  skew = serverNow - Date.now()
}

/** Business time in milliseconds, moving. Null until the first answer arrives. */
export function useBusinessNow(): number | null {
  const local = useSyncExternalStore(subscribe, () => now)
  const clock = useOverview().data?.clock
  return clock ? businessTime(clock, local + skew) : null
}
