import { ArrowsLeftRight, Brain, CalendarBlank, ChatsCircle, Check, Copy } from '@phosphor-icons/react'
import { motion } from 'motion/react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useActivity } from '@/api/queries'
import type { TrackedInvoice } from '@/api/types'
import { Button, ButtonLink } from '@/components/ui/Button'
import { eventLook } from '@/features/activity/looks'
import { cx } from '@/lib/cx'
import { endOfMonth, formatAhead, formatDate, formatLongDate, toDay } from '@/lib/dates'
import { formatMoney, formatMoneyShort } from '@/lib/format'
import { forecast, promisedParts } from '@/lib/money'

const SHOWN = 3

/** Meera's side of the dashboard: who she is, what is coming, and what the agent has just done. */
export function MeeraPanel({ invoices, now }: { invoices: TrackedInvoice[]; now: number }) {
  const billed = invoices.reduce((sum, invoice) => sum + invoice.amount - invoice.credited, 0)
  const secured = invoices.reduce((sum, invoice) => sum + invoice.received + (invoice.status === 'promised' ? invoice.balance : 0), 0)
  const emails = invoices.filter((invoice) => invoice.next_timer === 'send_step' && invoice.next_at).map((invoice) => Date.parse(invoice.next_at ?? ''))
  const nextEmail = emails.length ? formatAhead(Math.min(...emails) - now) : 'None planned'

  return (
    <div className="flex min-h-full flex-col gap-5 p-2">
      <section>
        <div className="silk h-28 rounded-xl" />
        <div className="px-3">
          <span className="relative -mt-9 flex size-[72px] items-center justify-center rounded-full border-4 border-surface bg-[#fbd3a1] text-2xl font-semibold text-[#7a3e00]">M</span>
          <h2 className="mt-2.5 text-xl font-semibold tracking-tight">Meera</h2>
          <p className="text-ink-2">Accounts receivable executive</p>
          <div className="mt-4 grid grid-cols-3 gap-2">
            <ButtonLink to="/ask" className="px-0!">
              <ChatsCircle weight="fill" className="size-4" />
              Ask
            </ButtonLink>
            <ButtonLink to="/payments" className="px-0!">
              <ArrowsLeftRight weight="bold" className="size-4" />
              Match
            </ButtonLink>
            <ButtonLink to="/learned" className="px-0!">
              <Brain weight="fill" className="size-4" />
              Teach
            </ButtonLink>
          </div>
        </div>
      </section>
      <div className="flex flex-col gap-2 px-3">
        <dl className="grid grid-cols-2 gap-2">
          <Fact label="Today" value={formatLongDate(now)} />
          <Fact label="Next email" value={nextEmail.charAt(0).toUpperCase() + nextEmail.slice(1)} />
        </dl>
        <Progress share={billed ? Math.round((secured / billed) * 100) : 0} />
      </div>
      <Upcoming invoices={invoices} now={now} />
      <JustNow />
      <div className="mt-auto px-1 pb-1">
        <ManagerAnswer invoices={invoices} now={now} />
      </div>
    </div>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-raised px-3 py-2.5">
      <dt className="text-sm text-ink-2">{label}</dt>
      <dd className="font-medium whitespace-nowrap">{value}</dd>
    </div>
  )
}

function Progress({ share }: { share: number }) {
  return (
    <div className="rounded-lg bg-raised px-3 py-2.5">
      <p className="flex justify-between">
        <span className="text-sm text-ink-2">Received or promised</span>
        <span className="font-medium tabular-nums">{share}%</span>
      </p>
      <div className="ticks relative mt-2.5 mb-1.5 h-2 rounded-full">
        <motion.div
          className="absolute inset-y-0 left-0 rounded-full bg-[linear-gradient(90deg,#ff6b5e,#e65bc4_38%,#6d6cf5_70%,#2fa8ff)]"
          initial={false}
          animate={{ width: `${share}%` }}
        />
        <motion.span
          className="absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-[5px] border-gray bg-white"
          initial={false}
          animate={{ left: `${share}%` }}
        />
      </div>
    </div>
  )
}

function Upcoming({ invoices, now }: { invoices: TrackedInvoice[]; now: number }) {
  const today = toDay(now)
  const next = invoices
    .filter((invoice) => invoice.status === 'promised')
    .flatMap((invoice) => promisedParts(invoice).map((part) => ({ ...part, invoice })))
    .filter((part) => part.due_on >= today)
    .toSorted((a, b) => a.due_on.localeCompare(b.due_on) || b.amount - a.amount)
    .slice(0, SHOWN)
  if (next.length === 0) return null
  return (
    <section className="px-3">
      <h2 className="mb-1.5 font-semibold">Promised next</h2>
      <ul>
        {next.map(({ invoice, due_on, amount }) => (
          <li key={invoice.number + due_on}>
            <Link to={`/invoices/${invoice.number}`} className="-mx-2 flex items-center gap-3 rounded-lg px-2 py-2 transition-colors hover:bg-raised">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-line-strong">
                <CalendarBlank weight="fill" className="size-[18px] text-blue" />
              </span>
              <span className="min-w-0">
                <span className="block truncate font-medium">{invoice.customer}</span>
                <span className="block text-sm text-ink-2 tabular-nums">
                  {formatMoney(amount)} by {formatDate(due_on)}
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

function JustNow() {
  const events = useActivity('all').data?.pages[0]?.items.slice(0, SHOWN) ?? []
  if (events.length === 0) return null
  return (
    <section className="px-3">
      <h2 className="mb-1.5 font-semibold">Just now</h2>
      <ul>
        {events.map((event) => {
          const { icon: EventIcon, className } = eventLook(event)
          return (
            <motion.li key={event.id} layout="position" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }}>
              <Link to={event.invoice_no ? `/invoices/${event.invoice_no}` : '/activity'} className="-mx-2 flex items-center gap-3 rounded-lg px-2 py-1.5 transition-colors hover:bg-raised">
                <span className={cx('flex size-7 shrink-0 items-center justify-center rounded-full', className)}>
                  <EventIcon weight="fill" className="size-3.5" />
                </span>
                <span className="min-w-0">
                  <span className="block truncate font-medium">{event.title}</span>
                  <span className="block truncate text-sm text-ink-2">{event.customer}</span>
                </span>
              </Link>
            </motion.li>
          )
        })}
      </ul>
    </section>
  )
}

function ManagerAnswer({ invoices, now }: { invoices: TrackedInvoice[]; now: number }) {
  const [copied, setCopied] = useState(false)
  const by = endOfMonth(now)
  const { received, claimed, promised, total } = forecast(invoices, by)
  const answer =
    total > 0
      ? `We expect about ${formatMoneyShort(total)} by ${formatLongDate(by)}. ${formatMoneyShort(received)} is confirmed, ${formatMoneyShort(claimed)} is said to be paid and needs checking, and ${formatMoneyShort(promised)} is promised.`
      : 'The reminders are out. No customer has paid or promised a date for this month yet.'

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(answer)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false)
    }
  }

  return (
    <section className="dusk rounded-xl p-4">
      <h2 className="text-lg font-semibold">If your manager asks</h2>
      <p className="mt-1.5 text-pretty text-ink-2">{answer}</p>
      <Button variant="primary" className="mt-4" onClick={copy}>
        {copied ? <Check weight="bold" className="size-4" /> : <Copy weight="fill" className="size-4" />}
        {copied ? 'Copied' : 'Copy this answer'}
      </Button>
    </section>
  )
}
