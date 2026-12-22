import { type ReactNode, useEffect, useRef } from 'react'
import { Link } from 'react-router'
import { cx } from '@/lib/cx'

export function ListGroup({ title, count, children }: { title: string; count: number; children: ReactNode }) {
  if (count === 0) return null
  return (
    <section>
      <h2 className="sticky top-0 z-10 flex h-9 items-center justify-between border-b border-line bg-surface px-4 text-sm text-ink-2">
        {title}
        <span className="tabular-nums">{count}</span>
      </h2>
      <ul className="divide-y divide-line border-b border-line">{children}</ul>
    </section>
  )
}

export function ListRow({ to, active, children }: { to: string; active: boolean; children: ReactNode }) {
  const row = useRef<HTMLLIElement>(null)
  /* Moving on after a decision, or with J and K, can reach a row that is off the screen. */
  useEffect(() => {
    if (active) row.current?.scrollIntoView({ block: 'nearest' })
  }, [active])
  return (
    <li ref={row} className="scroll-mt-9">
      <Link
        to={to}
        aria-current={active ? 'true' : undefined}
        className={cx('flex gap-3 px-4 py-3 transition-colors focus-visible:-outline-offset-2', active ? 'bg-raised' : 'hover:bg-raised/50')}
      >
        {children}
      </Link>
    </li>
  )
}
