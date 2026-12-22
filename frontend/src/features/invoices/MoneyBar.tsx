import { motion } from 'motion/react'
import { Link } from 'react-router'
import type { Status, TrackedInvoice } from '@/api/types'
import { toneFill } from '@/components/ui/Pill'
import { cx } from '@/lib/cx'
import { formatMoneyShort } from '@/lib/format'
import { statuses, statusOrder } from '@/lib/statuses'
import type { Tone } from '@/lib/tones'

interface Part {
  label: string
  tone: Tone
  amount: number
  count: number
  members: Status[]
}

const groups: { label: string; tone: Tone; members: Status[] }[] = [
  { label: 'Chasing', tone: 'purple', members: ['chasing'] },
  { label: 'Promised', tone: 'blue', members: ['promised'] },
  { label: 'To confirm', tone: 'orange', members: ['confirming'] },
  { label: 'Disputed', tone: 'red', members: ['disputed'] },
  { label: 'Other decisions', tone: 'gray', members: ['promise_missed', 'unsure', 'opted_out', 'no_reply'] },
  { label: 'Not started', tone: 'gray', members: ['not_started'] },
  { label: 'Received', tone: 'green', members: ['paid'] },
]

/** All the money, split by where it stands. The parts always add up to the total billed. */
export function MoneyBar({ invoices, current }: { invoices: TrackedInvoice[]; current: Status | null }) {
  const received = invoices.reduce((sum, invoice) => sum + invoice.received, 0)
  const parts: Part[] = groups
    .map((group) => {
      const inside = invoices.filter((invoice) => group.members.includes(invoice.status))
      const amount = group.label === 'Received' ? received : inside.reduce((sum, invoice) => sum + invoice.balance, 0)
      return { ...group, amount, count: inside.length }
    })
    .filter((part) => part.amount > 0)

  return (
    <div className="flex gap-1 max-sm:flex-col">
      {parts.map((part) => {
        const [first] = statusOrder.filter((status) => part.members.includes(status) && invoices.some((invoice) => invoice.status === status))
        const chosen = current !== null && part.members.includes(current)
        return (
          <motion.div
            key={part.label}
            layout
            className="min-w-0"
            style={{ flexBasis: 84 }}
            initial={false}
            animate={{ flexGrow: part.amount, opacity: current && !chosen ? 0.45 : 1 }}
            transition={{ type: 'spring', duration: 0.6, bounce: 0 }}
          >
            <Link to={chosen || !first ? '/invoices' : `/invoices?status=${first}`} title={chosen ? 'Show every invoice' : `Show ${statuses[first ?? 'chasing'].label.toLowerCase()}`} className="block rounded-lg">
              <span className={cx('block h-3 rounded-full', toneFill[part.tone])} />
              <span className="mt-2 block truncate font-semibold tabular-nums">{formatMoneyShort(part.amount)}</span>
              <span className="block truncate text-sm text-ink-2">{part.label}</span>
            </Link>
          </motion.div>
        )
      })}
    </div>
  )
}
