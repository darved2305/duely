import type { ComponentProps } from 'react'
import { Link } from 'react-router'
import { cx } from '@/lib/cx'

type Variant = 'primary' | 'outline' | 'quiet'

const base =
  'inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg px-3 text-sm font-medium whitespace-nowrap transition-colors disabled:opacity-45'

const variants: Record<Variant, string> = {
  primary: 'bg-ink text-surface enabled:hover:bg-ink/88 [a]:hover:bg-ink/88',
  outline: 'border border-line-strong text-ink enabled:hover:bg-raised [a]:hover:bg-raised',
  quiet: 'text-ink-2 enabled:hover:bg-raised enabled:hover:text-ink [a]:hover:bg-raised [a]:hover:text-ink',
}

export function Button({ variant = 'outline', className, ...props }: ComponentProps<'button'> & { variant?: Variant }) {
  return <button type="button" className={cx(base, variants[variant], className)} {...props} />
}

export function ButtonLink({ variant = 'outline', className, ...props }: ComponentProps<typeof Link> & { variant?: Variant }) {
  return <Link className={cx(base, variants[variant], className as string)} {...props} />
}

export function IconButton({ label, className, ...props }: ComponentProps<'button'> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cx(
        'inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-ink-2 transition-colors hover:bg-raised hover:text-ink',
        className,
      )}
      {...props}
    />
  )
}
