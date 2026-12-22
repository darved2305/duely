import { Link, useNavigate } from 'react-router'
import { useInvoices } from '@/api/queries'
import type { TrackedInvoice } from '@/api/types'
import { pages } from '@/app/pages'
import { PageHeader } from '@/components/layout/PageHeader'
import { StatusPill } from '@/components/StatusPill'
import { Avatar } from '@/components/ui/Avatar'
import { Empty } from '@/components/ui/Empty'
import { useBusinessNow } from '@/lib/clock'
import { daysBetween } from '@/lib/dates'
import { formatMoney, formatMoneyShort, plural } from '@/lib/format'
import { attentionOrder, statusOrder } from '@/lib/statuses'

/** What needs a person first, so one glance says how each customer stands. */
const urgency = [...attentionOrder, ...statusOrder.filter((status) => !attentionOrder.includes(status))]

function summarise(invoices: TrackedInvoice[]) {
  return Object.values(Object.groupBy(invoices, (invoice) => invoice.customer_slug))
    .filter((group) => group !== undefined)
    .map((group) => {
      const [first] = group as [TrackedInvoice, ...TrackedInvoice[]]
      const open = group.filter((invoice) => invoice.balance > 0 && invoice.status !== 'closed')
      return {
        slug: first.customer_slug,
        name: first.customer,
        contact: first.contact_name,
        balance: open.reduce((sum, invoice) => sum + invoice.balance, 0),
        received: group.reduce((sum, invoice) => sum + invoice.received, 0),
        oldest: open.map((invoice) => invoice.due_on).toSorted()[0],
        statuses: urgency.filter((status) => group.some((invoice) => invoice.status === status)),
      }
    })
    .toSorted((a, b) => b.balance - a.balance)
}

export function CustomersPage() {
  const { data: invoices, error } = useInvoices()
  const now = useBusinessNow()
  const navigate = useNavigate()
  if (error) return <Empty title="Customers could not be loaded">{error.message}</Empty>
  if (!invoices) return null
  const customers = summarise(invoices)
  const owing = customers.filter((customer) => customer.balance > 0)

  return (
    <>
      <PageHeader
        title="Customers"
        icon={pages.customers.icon}
        detail={`${owing.length} of ${customers.length} owe ${formatMoneyShort(owing.reduce((sum, customer) => sum + customer.balance, 0))}`}
      />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <table className="w-full border-collapse text-left">
          <thead className="sticky top-0 z-10 bg-surface text-sm text-ink-2 max-md:hidden">
            <tr className="border-b border-line [&>th]:h-10 [&>th]:font-normal">
              <th className="pl-6">Customer</th>
              <th className="text-right">Open</th>
              <th className="text-right">Received</th>
              <th className="pr-8 text-right">Oldest</th>
              <th className="pr-6">Status</th>
            </tr>
          </thead>
          <tbody>
            {customers.map((customer) => (
              <tr
                key={customer.slug}
                onClick={() => void navigate(`/customers/${customer.slug}`)}
                className="cursor-pointer border-b border-line transition-colors hover:bg-raised/50 max-md:grid max-md:grid-cols-[1fr_auto] max-md:gap-x-3 max-md:gap-y-2 max-md:px-5 max-md:py-3 md:h-15"
              >
                <td className="md:pl-6">
                  <Link to={`/customers/${customer.slug}`} onClick={(event) => event.stopPropagation()} className="flex items-center gap-3">
                    <Avatar name={customer.name} />
                    <span>
                      <span className="block font-medium">{customer.name}</span>
                      <span className="block text-sm text-ink-2">{customer.contact}</span>
                    </span>
                  </Link>
                </td>
                <td className="text-right font-medium tabular-nums">{formatMoney(customer.balance)}</td>
                <td className="text-right text-ink-2 tabular-nums max-md:hidden">{formatMoney(customer.received)}</td>
                <td className="text-right text-ink-2 tabular-nums max-md:hidden md:pr-8">
                  {customer.oldest && now !== null ? `${plural(daysBetween(customer.oldest, now), 'day')} overdue` : 'Nothing open'}
                </td>
                <td className="max-md:col-span-2 md:pr-6">
                  <span className="flex flex-wrap gap-1.5">
                    {customer.statuses.map((status) => (
                      <StatusPill key={status} status={status} />
                    ))}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
