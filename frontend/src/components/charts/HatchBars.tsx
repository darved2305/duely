import { motion } from 'motion/react'
import { Link } from 'react-router'
import { toneFill } from '@/components/ui/Pill'
import type { Tone } from '@/lib/tones'
import { cx } from '@/lib/cx'

export interface Bar {
  label: string
  detail: string
  /** Shown in the bubble above the column. */
  count: string
  share: number
  tone: Tone
  href: string
}

/** Shares of one whole. A full column is 100%, so the hatched part is the rest of it. */
export function HatchBars({ bars }: { bars: readonly Bar[] }) {
  const largest = Math.max(...bars.map((bar) => bar.share))
  return (
    <ul className="grid flex-1 grid-cols-4 gap-3">
      {bars.map((bar, index) => {
        const percent = Math.round(bar.share * 100)
        return (
          <li key={bar.label}>
            <Link to={bar.href} className="group flex h-full flex-col gap-2.5 rounded-lg" aria-label={`${bar.label}: ${bar.detail}, ${bar.count}, ${percent}% of open money`}>
              <span className="hatch relative flex min-h-52 flex-1 flex-col justify-end rounded-lg">
                <span
                  className={cx(
                    'relative mx-auto mb-2 rounded-full bg-ink px-2 py-0.5 text-xs font-medium whitespace-nowrap text-surface transition-opacity',
                    'after:absolute after:top-full after:left-1/2 after:-translate-x-1/2 after:border-4 after:border-transparent after:border-t-ink',
                    bar.share === largest ? '' : 'opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100',
                  )}
                >
                  {bar.count}
                </span>
                <motion.span
                  className={cx(
                    'flex min-h-7 items-end rounded-lg px-2.5 pb-1 text-sm font-semibold tabular-nums',
                    toneFill[bar.tone],
                    bar.tone === 'orange' ? 'text-black' : 'text-white',
                  )}
                  initial={{ height: 0 }}
                  animate={{ height: `${percent}%` }}
                  transition={{ type: 'spring', duration: 0.6, bounce: 0, delay: index * 0.05 }}
                >
                  {percent}%
                </motion.span>
              </span>
              <span className="min-w-0">
                <span className="block truncate text-sm text-ink-2 transition-colors group-hover:text-ink">{bar.label}</span>
                <span className="block truncate text-sm font-medium tabular-nums">{bar.detail}</span>
              </span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}
