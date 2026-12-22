import type { Icon } from '@phosphor-icons/react'
import { motion } from 'motion/react'
import { useId } from 'react'
import { cx } from '@/lib/cx'

export interface TabItem<T extends string> {
  value: T
  label: string
  icon?: Icon
  count?: number
}

interface TabsProps<T extends string> {
  label: string
  items: readonly TabItem<T>[]
  value: T
  onChange: (value: T) => void
}

export function Tabs<T extends string>({ label, items, value, onChange }: TabsProps<T>) {
  const group = useId()
  return (
    <div role="tablist" aria-label={label} className="flex shrink-0 gap-6 overflow-x-auto border-b border-line px-6 [scrollbar-width:none]">
      {items.map(({ value: tab, label: text, icon: TabIcon, count }) => {
        const active = tab === value
        return (
          <button
            key={tab}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab)}
            className={cx(
              'relative flex h-12 shrink-0 items-center gap-2 font-medium whitespace-nowrap transition-colors focus-visible:-outline-offset-2',
              active ? 'text-ink' : 'text-ink-2 hover:text-ink',
            )}
          >
            {TabIcon ? <TabIcon weight="fill" className="size-4" /> : null}
            {text}
            {count === undefined ? null : <span className="text-sm text-ink-3 tabular-nums">{count}</span>}
            {active ? (
              <motion.span
                layoutId={group}
                transition={{ type: 'spring', duration: 0.35, bounce: 0 }}
                className="absolute inset-x-0 -bottom-px h-0.5 rounded-full bg-ink"
              />
            ) : null}
          </button>
        )
      })}
    </div>
  )
}
