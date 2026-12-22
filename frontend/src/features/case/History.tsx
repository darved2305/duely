import { useState } from 'react'
import type { ActivityEvent, InvoiceDetail, SentEmail } from '@/api/types'
import { eventLook } from '@/features/activity/looks'
import { cx } from '@/lib/cx'
import { formatDate, formatTime } from '@/lib/dates'

/** Everything that happened to one invoice, newest first. */
export function History({ invoice }: { invoice: InvoiceDetail }) {
  const emails = new Map(invoice.emails_sent.map((email) => [email.id, email]))
  return (
    <ol className="relative before:absolute before:inset-y-3 before:left-[13px] before:border-l before:border-line">
      {invoice.events.toReversed().map((event) => (
        <Row key={event.id} event={event} email={event.email_id ? emails.get(event.email_id) : undefined} />
      ))}
    </ol>
  )
}

function Row({ event, email }: { event: ActivityEvent; email?: SentEmail }) {
  const [open, setOpen] = useState(false)
  const { icon: EventIcon, className } = eventLook(event)
  return (
    <li className="relative flex gap-3 py-2">
      <span className={cx('z-[1] flex size-7 shrink-0 items-center justify-center rounded-full ring-4 ring-surface', className)}>
        <EventIcon weight="fill" className="size-3.5" />
      </span>
      <div className="min-w-0 flex-1 pt-0.5">
        <p className="flex items-baseline justify-between gap-3">
          <span className="font-medium">{event.title}</span>
          <time className="shrink-0 text-sm text-ink-3 tabular-nums">
            {formatDate(event.business_at)}, {formatTime(event.business_at)}
          </time>
        </p>
        <p className="text-pretty text-ink-2">{event.reason}</p>
        {email ? (
          <>
            <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="mt-0.5 rounded text-sm font-medium text-blue-ink hover:underline">
              {open ? 'Hide the email' : 'Read the email'}
            </button>
            {open ? (
              <div className="mt-2 rounded-lg bg-raised p-3 text-sm">
                <p className="font-medium">{email.subject}</p>
                <p className="mb-2 truncate text-ink-2">To {email.to}</p>
                <p className="whitespace-pre-wrap">{email.body}</p>
              </div>
            ) : null}
          </>
        ) : null}
      </div>
    </li>
  )
}
