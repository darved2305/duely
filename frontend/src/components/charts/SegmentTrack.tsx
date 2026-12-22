import { motion } from 'motion/react'
import { toneFill } from '@/components/ui/Pill'
import type { Tone } from '@/lib/tones'
import { cx } from '@/lib/cx'

export interface Segment {
  label: string
  amount: string
  value: number
  tone: Tone
}

/** One total split into parts. Each part is labelled where it starts. */
export function SegmentTrack({ segments }: { segments: readonly Segment[] }) {
  const shown = segments.filter((segment) => segment.value > 0)
  return (
    <div className="flex min-h-40 flex-1 gap-1">
      {shown.map((segment) => (
        <motion.div
          key={segment.label}
          className="flex min-w-0 flex-col"
          initial={{ flexGrow: 0 }}
          animate={{ flexGrow: segment.value }}
          style={{ flexBasis: 76 }}
          transition={{ type: 'spring', duration: 0.6, bounce: 0 }}
        >
          <div className="flex-1 border-l border-line-strong pl-2.5">
            <p className="font-semibold whitespace-nowrap tabular-nums">{segment.amount}</p>
            <p className="text-sm text-pretty text-ink-2">{segment.label}</p>
          </div>
          <div className="hatch py-2">
            <div className={cx('h-3 rounded-full', toneFill[segment.tone])} />
          </div>
        </motion.div>
      ))}
    </div>
  )
}
