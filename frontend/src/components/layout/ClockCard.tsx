import { FastForward, Pause, Play } from '@phosphor-icons/react'
import { useChangeClock, useOverview } from '@/api/queries'
import { useBusinessNow } from '@/lib/clock'
import { DAY_MS, formatTime, formatWeekdayShort } from '@/lib/dates'

const speeds = [
  { seconds: 5, label: '1 day = 5 seconds' },
  { seconds: 20, label: '1 day = 20 seconds' },
  { seconds: 60, label: '1 day = 1 minute' },
  { seconds: 300, label: '1 day = 5 minutes' },
  { seconds: 86_400, label: 'Real time' },
]

const RADIUS = 15
const LENGTH = 2 * Math.PI * RADIUS
const INDIA_OFFSET = 5.5 * 3_600_000

/** The agent's clock. Everything it does is timed by this, so a week can pass during a call. */
export function ClockCard() {
  const clock = useOverview().data?.clock
  const now = useBusinessNow()
  const change = useChangeClock()
  if (!clock || now === null) return <div className="h-[118px] rounded-xl bg-raised" />

  const throughDay = ((now + INDIA_OFFSET) % DAY_MS) / DAY_MS
  const known = speeds.some((speed) => speed.seconds === clock.seconds_per_day)
  const button = 'flex size-7 items-center justify-center rounded-lg text-ink-2 transition-colors hover:bg-raised-strong hover:text-ink'

  return (
    <section aria-label="The agent's clock" className="rounded-xl bg-raised p-3">
      <div className="flex items-center gap-3">
        <svg aria-hidden viewBox="0 0 36 36" className="size-9 -rotate-90">
          <circle cx="18" cy="18" r={RADIUS} fill="none" strokeWidth="3.5" className="stroke-raised-strong" />
          <circle
            cx="18"
            cy="18"
            r={RADIUS}
            fill="none"
            strokeWidth="3.5"
            strokeLinecap="round"
            strokeDasharray={`${LENGTH * throughDay} ${LENGTH}`}
            className={clock.paused ? 'stroke-ink-3' : 'stroke-ink'}
          />
        </svg>
        <div className="min-w-0">
          <p className="font-semibold whitespace-nowrap tabular-nums">{formatWeekdayShort(now)}</p>
          <p className="text-sm text-ink-2 tabular-nums">{clock.paused ? 'Paused' : formatTime(now)}</p>
        </div>
        <div className="ml-auto flex">
          <button
            type="button"
            className={button}
            title={clock.paused ? 'Let time run' : 'Pause time'}
            aria-label={clock.paused ? 'Let time run' : 'Pause time'}
            onClick={() => change.mutate({ paused: !clock.paused })}
          >
            {clock.paused ? <Play weight="fill" className="size-4" /> : <Pause weight="fill" className="size-4" />}
          </button>
          <button
            type="button"
            className={button}
            title="Skip to the next thing due"
            aria-label="Skip to the next thing due"
            onClick={() => change.mutate({ skip_to_next: true })}
          >
            <FastForward weight="fill" className="size-4" />
          </button>
        </div>
      </div>
      <select
        aria-label="Clock speed"
        value={clock.seconds_per_day}
        onChange={(event) => change.mutate({ seconds_per_day: Number(event.target.value) })}
        className="mt-2.5 h-8 w-full rounded-lg border border-line-strong bg-surface px-2 text-sm"
      >
        {known ? null : <option value={clock.seconds_per_day}>1 day = {clock.seconds_per_day} seconds</option>}
        {speeds.map((speed) => (
          <option key={speed.seconds} value={speed.seconds}>
            {speed.label}
          </option>
        ))}
      </select>
    </section>
  )
}
