import { cx } from '@/lib/cx'

const RADIUS = 17
const LENGTH = 2 * Math.PI * RADIUS

/** One dash for each case that is waiting. */
export function DashRing({ left, className }: { left: number; className: string }) {
  const total = Math.max(left, 1)
  const slot = LENGTH / total
  const gap = total > 1 ? Math.min(5.5, slot * 0.6) : 0
  return (
    <span className="relative inline-flex size-11 shrink-0 items-center justify-center">
      <svg aria-hidden viewBox="0 0 44 44" className="absolute inset-0 -rotate-90">
        {Array.from({ length: total }, (_, index) => (
          <circle
            key={index}
            cx="22"
            cy="22"
            r={RADIUS}
            fill="none"
            strokeWidth="3.5"
            strokeLinecap="round"
            stroke="currentColor"
            strokeDasharray={`${Math.max(slot - gap, 0.1)} ${LENGTH}`}
            strokeDashoffset={-(index * slot + gap / 2)}
            className={cx('transition-colors duration-300', index < left ? className : 'text-raised-strong')}
          />
        ))}
      </svg>
      <span className="font-semibold tabular-nums">{left}</span>
    </span>
  )
}
