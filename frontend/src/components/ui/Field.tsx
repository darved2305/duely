import { CaretDown } from '@phosphor-icons/react'
import type { ComponentProps } from 'react'
import { cx } from '@/lib/cx'

const control =
  'rounded-lg border border-line-strong bg-surface text-base text-ink transition-colors hover:border-ink-3 focus-visible:outline-offset-0'

export function TextInput({ className, ...props }: ComponentProps<'input'>) {
  return <input className={cx(control, 'h-9 px-3', className)} {...props} />
}

export function TextArea({ className, ...props }: ComponentProps<'textarea'>) {
  return <textarea className={cx(control, 'field-sizing-content w-full resize-none px-3 py-2.5 leading-relaxed', className)} {...props} />
}

export function Select({ className, children, ...props }: ComponentProps<'select'>) {
  return (
    <span className={cx('relative inline-flex', className)}>
      <select className={cx(control, 'h-9 w-full appearance-none truncate pr-8 pl-3')} {...props}>
        {children}
      </select>
      <CaretDown aria-hidden className="pointer-events-none absolute top-3 right-2.5 size-3 text-ink-2" weight="bold" />
    </span>
  )
}

export function Checkbox({ className, ...props }: Omit<ComponentProps<'input'>, 'type'>) {
  return (
    <input
      type="checkbox"
      className={cx(
        'checkbox size-4 shrink-0 cursor-pointer appearance-none rounded-[5px] border border-ink-3 transition-colors not-disabled:hover:border-ink checked:border-blue checked:bg-blue disabled:cursor-not-allowed disabled:opacity-35',
        className,
      )}
      {...props}
    />
  )
}

/** Whole rupees, shown with Indian digit grouping while someone types. */
export function MoneyInput({
  value,
  onChange,
  className,
  ...props
}: Omit<ComponentProps<'input'>, 'value' | 'onChange'> & { value: number; onChange: (value: number) => void }) {
  return (
    <span className={cx('relative inline-flex', className)}>
      <span aria-hidden className="absolute top-2 left-3 text-ink-3">
        ₹
      </span>
      <input
        inputMode="numeric"
        autoComplete="off"
        placeholder="0"
        className={cx(control, 'h-9 w-full pr-3 pl-7 text-right tabular-nums')}
        value={value === 0 ? '' : value.toLocaleString('en-IN')}
        onChange={(event) => onChange(Number(event.target.value.replace(/\D/g, '').slice(0, 10)))}
        {...props}
      />
    </span>
  )
}
