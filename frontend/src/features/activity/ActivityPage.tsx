import { AnimatePresence, motion } from 'motion/react'
import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useActivity } from '@/api/queries'
import type { ActivityEvent, EventKind } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { Empty } from '@/components/ui/Empty'
import { type TabItem, Tabs } from '@/components/ui/Tabs'
import { pages } from '@/app/pages'
import { cx } from '@/lib/cx'
import { formatTime, formatWeekday, toDay } from '@/lib/dates'
import { eventLook } from './looks'

type Filter = EventKind | 'all'

const tabs: TabItem<Filter>[] = [
  { value: 'all', label: 'Everything' },
  { value: 'email_sent', label: 'Emails sent' },
  { value: 'reply_read', label: 'Replies read' },
  { value: 'status_changed', label: 'Status changes' },
  { value: 'person_acted', label: 'Done by people' },
]

export function ActivityPage() {
  const [params, setParams] = useSearchParams()
  const filter = (params.get('show') as Filter | null) ?? 'all'
  const { data, error, hasNextPage, fetchNextPage, isFetchingNextPage } = useActivity(filter)
  const events = useMemo(() => data?.pages.flatMap((page) => page.items) ?? [], [data])
  const days = Object.entries(Object.groupBy(events, (event) => toDay(event.business_at)))

  return (
    <>
      <PageHeader title="Activity" icon={pages.activity.icon} />
      <Tabs label="Show" items={tabs} value={filter} onChange={(next) => setParams(next === 'all' ? {} : { show: next })} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-4xl px-6 pb-12">
          {error ? <Empty title="Activity could not be loaded">{error.message}</Empty> : null}
          {data && events.length === 0 ? <Empty title="Nothing yet">Everything the agent does appears here as it happens.</Empty> : null}
          {days.map(([day, items = []]) => (
            <section key={day}>
              <h2 className="sticky top-0 z-10 flex h-11 items-end bg-surface pb-2 text-sm text-ink-2">{formatWeekday(day)}</h2>
              <ol className="divide-y divide-line border-y border-line">
                <AnimatePresence initial={false}>
                  {items.map((event) => (
                    <Row key={event.id} event={event} />
                  ))}
                </AnimatePresence>
              </ol>
            </section>
          ))}
          {hasNextPage ? (
            <div className="flex justify-center pt-6">
              <Button disabled={isFetchingNextPage} onClick={() => void fetchNextPage()}>
                Show earlier activity
              </Button>
            </div>
          ) : null}
        </div>
      </div>
    </>
  )
}

function Row({ event }: { event: ActivityEvent }) {
  const { icon: EventIcon, className } = eventLook(event)
  return (
    <motion.li
      layout="position"
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: 'spring', duration: 0.35, bounce: 0 }}
      className="flex gap-3.5 py-3"
    >
      <span className={cx('mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full', className)}>
        <EventIcon weight="fill" className="size-4" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-baseline gap-x-2">
          <span className="font-medium">{event.title}</span>
          {event.invoice_no ? (
            <Link to={`/invoices/${event.invoice_no}`} className="text-ink-2 hover:text-ink hover:underline">
              {event.invoice_no}, {event.customer}
            </Link>
          ) : null}
        </p>
        <p className="text-pretty text-ink-2">{event.reason}</p>
        {event.kind === 'reply_read' && event.reply_text ? (
          <p className="mt-1.5 line-clamp-2 border-l-2 border-line-strong pl-3 text-pretty text-ink-2">“{event.reply_text}”</p>
        ) : null}
      </div>
      <time className="shrink-0 pt-px text-sm text-ink-3 tabular-nums">{formatTime(event.business_at)}</time>
    </motion.li>
  )
}
