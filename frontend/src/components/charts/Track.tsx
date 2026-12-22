import { usePlaybook } from '@/api/queries'
import type { TrackedInvoice } from '@/api/types'
import { toneFill } from '@/components/ui/Pill'
import { useBusinessNow } from '@/lib/clock'
import { cx } from '@/lib/cx'
import { DAY_MS, formatDate } from '@/lib/dates'
import { claimTones, statuses } from '@/lib/statuses'

type Tracked = Pick<TrackedInvoice, 'customer_slug' | 'status' | 'chasing_since' | 'status_since' | 'emails' | 'replies'>

const TICK = 'transition-[width,left] duration-200 ease-linear'

/**
 * One invoice's chase, from day 0 to the day silence is flagged. The line grows in real time while the agent
 * is chasing and stops where the customer's answer stopped it.
 */
export function Track({ invoice, large = false }: { invoice: Tracked; large?: boolean }) {
  const now = useBusinessNow()
  const playbook = usePlaybook(invoice.customer_slug)
  if (!playbook) return null

  const length = playbook.silence_day * DAY_MS
  const start = invoice.chasing_since ? Date.parse(invoice.chasing_since) : null
  const place = (moment: number) => (start === null ? 0 : Math.min(Math.max((moment - start) / length, 0), 1) * 100)
  const end = invoice.status === 'chasing' ? now : invoice.status_since ? Date.parse(invoice.status_since) : null
  const reached = end === null ? 0 : place(end)
  const sent = new Map(invoice.emails.filter((email) => email.status === 'sent').map((email) => [email.step, Date.parse(email.at)]))
  const replies = start === null ? [] : invoice.replies.filter((reply) => Date.parse(reply.at) >= start)
  const { tone } = statuses[invoice.status]

  const summary = [`${sent.size} of ${playbook.steps.length} emails sent`, `${replies.length} ${replies.length === 1 ? 'reply' : 'replies'}`]

  return (
    <div role="img" aria-label={summary.join(', ')} className={cx('w-full', large ? 'pt-1' : 'px-1')}>
      <div className={cx('relative', large ? 'h-6' : 'h-4')}>
        <span className="hatch absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full" />
        <span
          className={cx('absolute top-1/2 left-0 h-1.5 -translate-y-1/2 rounded-full', TICK, toneFill[tone], tone === 'gray' && 'bg-gray/60')}
          style={{ width: `${reached}%` }}
        />
        {playbook.steps.map((step) => {
          const at = sent.get(step.number)
          return (
            <span
              key={step.number}
              title={at ? `${step.name}, sent ${formatDate(at)}` : `${step.name}, day ${step.day}`}
              className={cx(
                'absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 transition-colors duration-300',
                large ? 'size-4' : 'size-3',
                at ? cx('border-surface', toneFill[tone], tone === 'gray' && 'bg-gray') : 'border-line-strong bg-surface',
              )}
              style={{ left: `${at ? place(at) : (step.day / playbook.silence_day) * 100}%` }}
            />
          )
        })}
        {replies.map((reply, index) => (
          <span
            key={`${reply.at}${index}`}
            title={`Replied ${formatDate(reply.at)}`}
            className={cx('absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rotate-45 rounded-[3px] ring-2 ring-surface', toneFill[claimTones[reply.kind]])}
            style={{ left: `${place(Date.parse(reply.at))}%` }}
          />
        ))}
        {invoice.status === 'chasing' && now !== null ? (
          <span className={cx('absolute top-1/2 h-full w-0.5 -translate-y-1/2 rounded-full bg-ink', TICK)} style={{ left: `${reached}%` }} />
        ) : null}
      </div>
      {large ? (
        <div className="relative mt-1.5 h-9 text-xs">
          {playbook.steps.map((step) => (
            <span
              key={step.number}
              className={cx('absolute leading-4 whitespace-nowrap', step.day > 0 && '-translate-x-1/2')}
              style={{ left: `${(step.day / playbook.silence_day) * 100}%` }}
            >
              <span className="block font-medium">{step.name}</span>
              <span className="text-ink-3">Day {step.day}</span>
            </span>
          ))}
          <span className="absolute right-0 text-right leading-4 text-ink-3 max-sm:hidden">
            <span className="block">Silence</span>
            Day {playbook.silence_day}
          </span>
        </div>
      ) : null}
    </div>
  )
}
