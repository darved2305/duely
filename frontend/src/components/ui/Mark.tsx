import { cx } from '@/lib/cx'

/** The agent's mark: a D with a tick. Used wherever the agent itself is speaking. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 32 32" className={cx('shrink-0', className)}>
      <rect width="32" height="32" rx="9" fill="#1b94ed" />
      <path d="M8.500 7H15.500a9 9 0 0 1 0 18H8.500Z" fill="#fff" />
      <path d="m12 16.300 2.900 2.900 5-5.800" fill="none" stroke="#1b94ed" strokeWidth="2.600" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
