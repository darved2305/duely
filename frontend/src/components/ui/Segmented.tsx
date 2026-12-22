import { motion } from 'motion/react'
import { useId } from 'react'
import { cx } from '@/lib/cx'

interface SegmentedProps<T extends string> {
  label: string
  options: readonly { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
}

export function Segmented<T extends string>({ label, options, value, onChange }: SegmentedProps<T>) {
  const group = useId()
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex shrink-0 rounded-lg bg-raised p-0.5">
      {options.map((option) => {
        const active = option.value === value
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(option.value)}
            className={cx(
              'relative h-7 rounded-md px-2.5 text-sm font-medium whitespace-nowrap transition-colors',
              active ? 'text-ink' : 'text-ink-2 hover:text-ink',
            )}
          >
            {active ? (
              <motion.span
                layoutId={group}
                transition={{ type: 'spring', duration: 0.3, bounce: 0.1 }}
                className="absolute inset-0 rounded-md border border-line-strong bg-surface"
              />
            ) : null}
            <span className="relative">{option.label}</span>
          </button>
        )
      })}
    </div>
  )
}
