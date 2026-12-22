import { type Icon, HandCoins, Receipt, Stamp } from '@phosphor-icons/react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useAttention, useInvoices, useOverview } from '@/api/queries'
import type { AttentionItem, Status, TrackedInvoice } from '@/api/types'
import { pages } from '@/app/pages'
import { DashRing } from '@/components/charts/DashRing'
import { HatchBars } from '@/components/charts/HatchBars'
import { SegmentTrack } from '@/components/charts/SegmentTrack'
import { PageHeader } from '@/components/layout/PageHeader'
import { StatusPill } from '@/components/StatusPill'
import { Avatar } from '@/components/ui/Avatar'
import { Empty } from '@/components/ui/Empty'
import { toneText } from '@/components/ui/Pill'
import { BeforeStart } from '@/features/attention/AllClear'
import { useBusinessNow } from '@/lib/clock'
import { cx } from '@/lib/cx'
import { endOfMonth, formatLongDate, formatWeekday, hourOfDay } from '@/lib/dates'
import { formatMoney, formatMoneyShort, plural } from '@/lib/format'
import { forecast } from '@/lib/money'
import type { Tone } from '@/lib/tones'
import { MeeraPanel } from './MeeraPanel'

const greeting = (hour: number) => (hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening')

/** The dashboard. Every number comes from the database and moves as replies arrive. */
export function TodayPage() {
  const now = useBusinessNow()
  const { data: invoices, error } = useInvoices()
  const attention = useAttention().data
  const overview = useOverview().data
  if (error) return <Empty title="The dashboard could not be loaded">{error.message}</Empty>
  if (!invoices || !attention || !overview || now === null) return null

  const waiting = overview.statuses.not_started
  if (waiting?.count === invoices.length) return <BeforeStart count={waiting.count} balance={waiting.balance} />

  const open = invoices.filter((invoice) => invoice.balance > 0 && invoice.status !== 'closed')
  const openBalance = sum(open)
  const paid = invoices.filter((invoice) => invoice.received > 0)

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <PageHeader title={`${greeting(hourOfDay(now))}, Meera`} icon={pages.today.icon} detail={formatWeekday(now)} />
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto flex max-w-5xl flex-col gap-7 p-6 pb-12">
            <div className="grid gap-4 sm:grid-cols-3">
              <Stat
                label="Needs your decision"
                value={String(overview.needs_attention)}
                detail={attention.items.length ? `${formatMoneyShort(sum(attention.items))} depends on them` : 'Nothing is waiting for you'}
                icon={Stamp}
                tone="orange"
              />
              <Stat
                label="Received"
                value={formatMoneyShort(overview.received)}
                detail={paid.length ? `From ${plural(paid.length, 'invoice')}` : 'No payment confirmed yet'}
                icon={HandCoins}
                tone="green"
              />
              <Stat label="Still open" value={formatMoneyShort(openBalance)} detail={`${plural(open.length, 'invoice')}, all past their due date`} icon={Receipt} tone="purple" />
            </div>
            <Section title="Waiting for you" detail={plural(attention.items.length, 'case')}>
              <Workload items={attention.items} />
            </Section>
            <div className="grid gap-4 lg:grid-cols-2">
              <Collections invoices={invoices} now={now} />
              <OpenMoney open={open} total={openBalance} />
            </div>
            {attention.items.length > 0 ? <DecideNext items={attention.items} /> : null}
          </div>
        </div>
      </div>
      <aside aria-label="Meera and what is coming up" className="hidden w-80 shrink-0 overflow-y-auto border-l border-line xl:block">
        <MeeraPanel invoices={invoices} now={now} />
      </aside>
    </div>
  )
}

const sum = (invoices: { balance: number }[]) => invoices.reduce((total, invoice) => total + invoice.balance, 0)

function Stat({ label, value, detail, icon: StatIcon, tone }: { label: string; value: string; detail: string; icon: Icon; tone: Tone }) {
  return (
    <div className="dots rounded-xl border border-line p-4">
      <p className="flex items-start justify-between text-ink-2">
        {label}
        <StatIcon weight="fill" className={cx('size-6', toneText[tone])} />
      </p>
      <p className="mt-3 text-3xl font-semibold tracking-tight tabular-nums">{value}</p>
      <p className="mt-1.5 text-sm text-ink-2">{detail}</p>
    </div>
  )
}

function Section({ title, detail, children }: { title: string; detail: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-3 flex items-baseline justify-between">
        <h2 className="text-lg font-semibold">{title}</h2>
        <span className="text-sm text-ink-2">{detail}</span>
      </div>
      {children}
    </section>
  )
}

const buckets: { label: string; tone: Tone; members: Status[] }[] = [
  { label: 'Says paid', tone: 'orange', members: ['confirming'] },
  { label: 'Disputes', tone: 'red', members: ['disputed'] },
  { label: 'Promise passed', tone: 'orange', members: ['promise_missed'] },
  { label: 'Other cases', tone: 'gray', members: ['unsure', 'opted_out', 'no_reply'] },
]

function Workload({ items }: { items: AttentionItem[] }) {
  return (
    <ul className="grid grid-cols-2 overflow-hidden rounded-xl border border-line lg:grid-cols-4">
      {buckets.map(({ label, tone, members }) => {
        const inside = items.filter((item) => members.includes(item.status))
        return (
          <li key={label} className="-mt-px -ml-px border-t border-l border-line">
            <Link
              to={inside[0] ? `/attention/${inside[0].number}` : '/attention'}
              className="flex h-full items-center gap-2.5 p-3 transition-colors hover:bg-raised/60 focus-visible:-outline-offset-2 sm:gap-3 sm:p-3.5"
            >
              <DashRing left={inside.length} className={toneText[tone]} />
              <span className="min-w-0">
                <span className="block truncate font-medium">{label}</span>
                <span className="block text-sm text-ink-2 tabular-nums">{inside.length ? formatMoneyShort(sum(inside)) : 'None'}</span>
              </span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

function ChartCard({ title, detail, children }: { title: string; detail: string; children: ReactNode }) {
  return (
    <section className="flex flex-col rounded-xl border border-line p-5">
      <h2 className="font-semibold">{title}</h2>
      <p className="mb-5 text-sm text-ink-2">{detail}</p>
      {children}
    </section>
  )
}

function Collections({ invoices, now }: { invoices: TrackedInvoice[]; now: number }) {
  const by = endOfMonth(now)
  const { received, claimed, promised, total } = forecast(invoices, by)
  const segments = [
    { label: 'Received', value: received, tone: 'green' as const },
    { label: 'Said to be paid', value: claimed, tone: 'orange' as const },
    { label: 'Promised', value: promised, tone: 'blue' as const },
  ].map((segment) => ({ ...segment, amount: formatMoneyShort(segment.value) }))
  return (
    <ChartCard title="Expected this month" detail="Received, said to be paid and promised">
      <p className="mb-6 flex flex-wrap items-baseline gap-x-2">
        <span className="text-4xl font-semibold tracking-tight tabular-nums">{formatMoneyShort(total)}</span>
        <span className="text-ink-2">by {formatLongDate(by)}</span>
      </p>
      {total > 0 ? (
        <SegmentTrack segments={segments} />
      ) : (
        <div className="hatch flex min-h-40 flex-1 items-center justify-center rounded-lg text-ink-2">
          <span className="bg-surface px-3 py-1">No payment or promise for this month yet</span>
        </div>
      )}
    </ChartCard>
  )
}

function OpenMoney({ open, total }: { open: TrackedInvoice[]; total: number }) {
  const bar = (label: string, tone: Tone, href: string, members: (status: Status) => boolean) => {
    const inside = open.filter((invoice) => members(invoice.status))
    return { label, tone, href, detail: formatMoneyShort(sum(inside)), count: plural(inside.length, 'invoice'), share: total ? sum(inside) / total : 0 }
  }
  const sorted = new Set<Status>(['promised', 'disputed', 'confirming'])
  return (
    <ChartCard title="Where the open money stands" detail={`${formatMoney(total)} still open`}>
      <HatchBars
        bars={[
          bar('Promised', 'blue', '/invoices?status=promised', (status) => status === 'promised'),
          bar('Disputed', 'red', '/invoices?status=disputed', (status) => status === 'disputed'),
          bar('To confirm', 'orange', '/invoices?status=confirming', (status) => status === 'confirming'),
          bar('No date yet', 'gray', '/invoices', (status) => !sorted.has(status)),
        ]}
      />
    </ChartCard>
  )
}

const SHOWN = 5

function DecideNext({ items }: { items: AttentionItem[] }) {
  return (
    <Section
      title="Decide next"
      detail={
        <Link to="/attention" className="font-medium text-ink hover:underline">
          See all {items.length}
        </Link>
      }
    >
      <ul className="divide-y divide-line border-y border-line">
        {items.slice(0, SHOWN).map((item) => (
          <li key={item.number}>
            <Link to={`/attention/${item.number}`} className="-mx-3 flex items-center gap-3.5 rounded-lg px-3 py-3 transition-colors hover:bg-raised/60">
              <Avatar name={item.customer} />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{item.customer}</span>
                <span className="block truncate text-ink-2">{item.reason}</span>
              </span>
              <span className="text-right">
                <span className="block font-medium tabular-nums">{formatMoney(item.balance)}</span>
                <span className="block text-sm text-ink-3">{item.number}</span>
              </span>
              <span className="w-48 max-md:hidden">
                <StatusPill status={item.status} />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Section>
  )
}
