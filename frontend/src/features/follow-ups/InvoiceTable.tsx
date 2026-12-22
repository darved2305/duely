import { PaperPlaneTilt } from '@phosphor-icons/react'
import { AnimatePresence, motion } from 'motion/react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useAct, useInvoices } from '@/api/queries'
import type { TrackedInvoice } from '@/api/types'
import { useUi } from '@/app/ui'
import { NextStep } from '@/components/NextStep'
import { StatusPill } from '@/components/StatusPill'
import { Avatar } from '@/components/ui/Avatar'
import { Button } from '@/components/ui/Button'
import { Empty } from '@/components/ui/Empty'
import { Checkbox } from '@/components/ui/Field'
import { Segmented } from '@/components/ui/Segmented'
import { useBusinessNow } from '@/lib/clock'
import { daysBetween } from '@/lib/dates'
import { formatMoney, plural } from '@/lib/format'
import { eligibilityOf } from './scope'

const filters = [
  { value: 'open', label: 'All open', test: (invoice: TrackedInvoice) => invoice.balance > 0 && invoice.status !== 'closed' },
  { value: 'ready', label: 'Can be chased', test: (invoice: TrackedInvoice) => eligibilityOf(invoice).status !== 'blocked' },
  { value: 'chasing', label: 'Being chased', test: (invoice: TrackedInvoice) => invoice.status === 'chasing' },
  { value: 'promised', label: 'Promised', test: (invoice: TrackedInvoice) => invoice.status === 'promised' },
] as const

type Filter = (typeof filters)[number]['value']

export function InvoiceTable() {
  const invoices = useInvoices().data ?? []
  const now = useBusinessNow()
  const openStart = useUi((state) => state.openStart)
  const [params, setParams] = useSearchParams()
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set())

  const filter = (params.get('show') as Filter | null) ?? 'open'
  const test = filters.find((item) => item.value === filter)?.test ?? filters[0].test
  const shown = invoices.filter(test).toSorted((a, b) => a.due_on.localeCompare(b.due_on))
  const pickable = shown.filter((invoice) => eligibilityOf(invoice).status !== 'blocked')
  const chosen = pickable.filter((invoice) => picked.has(invoice.number))
  const allPicked = pickable.length > 0 && chosen.length === pickable.length

  const toggle = (number: string) =>
    setPicked((current) => {
      const next = new Set(current)
      if (!next.delete(number)) next.add(number)
      return next
    })

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 overflow-x-auto px-6 py-3 [scrollbar-width:none]">
        <Segmented
          label="Show invoices"
          options={filters}
          value={filter}
          onChange={(value) => {
            setPicked(new Set())
            setParams(value === 'open' ? {} : { show: value })
          }}
        />
      </div>
      <div className="min-h-0 flex-1 overflow-auto border-t border-line pb-20">
        {shown.length === 0 ? (
          <Empty title="No invoices here">Try another filter.</Empty>
        ) : (
          <table className="w-full min-w-[860px] border-separate border-spacing-0 text-left [&_td]:border-b [&_td]:border-line [&_th]:border-b [&_th]:border-line">
            <thead className="text-sm text-ink-2">
              <tr className="[&_th]:sticky [&_th]:top-0 [&_th]:z-10 [&_th]:h-10 [&_th]:bg-surface [&_th]:px-3 [&_th]:font-normal">
                <th className="w-10 pl-6!">
                  <Checkbox
                    className="block"
                    aria-label="Select all"
                    disabled={pickable.length === 0}
                    checked={allPicked}
                    onChange={() => setPicked(allPicked ? new Set() : new Set(pickable.map((invoice) => invoice.number)))}
                  />
                </th>
                <th>Customer</th>
                <th>Invoice</th>
                <th className="text-right">Open</th>
                <th className="text-right">Overdue</th>
                <th>Status</th>
                <th className="pr-6!">What happens next</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((invoice) => (
                <tr key={invoice.number} className="transition-colors hover:bg-raised/50 has-checked:bg-raised [&_td]:h-13 [&_td]:px-3">
                  <td className="pl-6!">
                    <Checkbox
                      className="block"
                      aria-label={`Select ${invoice.number}`}
                      disabled={eligibilityOf(invoice).status === 'blocked'}
                      checked={picked.has(invoice.number)}
                      onChange={() => toggle(invoice.number)}
                    />
                  </td>
                  <td>
                    <Link to={`/customers/${invoice.customer_slug}`} className="flex items-center gap-2.5 font-medium hover:underline">
                      <Avatar name={invoice.customer} size="sm" />
                      {invoice.customer}
                    </Link>
                  </td>
                  <td className="whitespace-nowrap">
                    <Link to={`/invoices/${invoice.number}`} className="text-ink-2 hover:text-ink hover:underline">
                      {invoice.number}
                    </Link>
                  </td>
                  <td className="text-right tabular-nums">{formatMoney(invoice.balance)}</td>
                  <td className="text-right text-ink-2 tabular-nums">{now === null ? '' : plural(daysBetween(invoice.due_on, now), 'day')}</td>
                  <td>
                    <StatusPill status={invoice.status} />
                  </td>
                  <td className="pr-6! text-ink-2">
                    <span className="flex items-center justify-between gap-3">
                      <NextStep invoice={invoice} />
                      {invoice.actions.includes('stop') ? <StopButton invoice={invoice} /> : null}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <AnimatePresence>
        {chosen.length > 0 ? (
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 12 }}
            transition={{ duration: 0.16 }}
            className="absolute inset-x-0 bottom-5 z-20 mx-auto flex w-fit items-center gap-2 rounded-xl border border-line-strong bg-surface p-2 pl-4 shadow-xl"
          >
            <p className="mr-2 tabular-nums">
              {plural(chosen.length, 'invoice')}, {formatMoney(chosen.reduce((sum, invoice) => sum + invoice.balance, 0))}
            </p>
            <Button variant="quiet" onClick={() => setPicked(new Set())}>
              Clear
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                openStart({ type: 'invoice', numbers: chosen.map((invoice) => invoice.number) })
                setPicked(new Set())
              }}
            >
              <PaperPlaneTilt weight="fill" className="size-4" />
              Start follow-ups
            </Button>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  )
}

function StopButton({ invoice }: { invoice: TrackedInvoice }) {
  const act = useAct(invoice)
  return (
    <Button variant="quiet" aria-label={`Stop chasing ${invoice.number}`} disabled={act.isPending} onClick={() => act.mutate({ action: 'stop' })}>
      Stop
    </Button>
  )
}
