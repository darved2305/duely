import { useMemo } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { X } from '@phosphor-icons/react'
import { useInvoices } from '@/api/queries'
import type { Status, TrackedInvoice } from '@/api/types'
import { pages } from '@/app/pages'
import { Track } from '@/components/charts/Track'
import { PageHeader } from '@/components/layout/PageHeader'
import { NextStep } from '@/components/NextStep'
import { StatusPill } from '@/components/StatusPill'
import { Avatar } from '@/components/ui/Avatar'
import { IconButton } from '@/components/ui/Button'
import { Empty } from '@/components/ui/Empty'
import { Overlay } from '@/components/ui/Overlay'
import { CaseView } from '@/features/case/CaseView'
import { formatMoney, plural } from '@/lib/format'
import { statuses } from '@/lib/statuses'
import { MoneyBar } from './MoneyBar'

export function InvoicesPage() {
  const { data: invoices, error } = useInvoices()
  const { number } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const status = params.get('status') as Status | null
  const shown = useMemo(() => invoices?.filter((invoice) => !status || invoice.status === status) ?? [], [invoices, status])
  const search = params.size ? `?${params}` : ''
  const total = shown.reduce((sum, invoice) => sum + invoice.balance, 0)

  if (error) return <Empty title="Invoices could not be loaded">{error.message}</Empty>
  if (!invoices) return null

  return (
    <>
      <PageHeader
        title={status ? statuses[status].plural : 'All invoices'}
        icon={pages.invoices.icon}
        detail={`${plural(shown.length, 'invoice')}, ${formatMoney(total)} owed`}
      />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="px-6 pt-5">
          <MoneyBar invoices={invoices} current={status} />
        </div>
        {shown.length === 0 ? (
          <Empty title="No invoices here">Nothing has this status right now.</Empty>
        ) : (
          <table className="mt-5 w-full border-collapse text-left">
            <thead className="sticky top-0 z-10 bg-surface text-sm text-ink-2 max-md:hidden">
              <tr className="border-y border-line [&>th]:h-9 [&>th]:font-normal">
                <th className="pl-6">Invoice</th>
                <th className="pr-6 text-right">Owed</th>
                <th>Status</th>
                <th className="w-[26%] min-w-48 px-4">The chase</th>
                <th className="pr-6">What happens next</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((invoice) => (
                <Row key={invoice.number} invoice={invoice} onOpen={() => void navigate(`/invoices/${invoice.number}${search}`)} />
              ))}
            </tbody>
          </table>
        )}
      </div>
      <Overlay open={Boolean(number)} onClose={() => void navigate(`/invoices${search}`)} label={number ?? 'Invoice'} shape="panel">
        <div className="flex h-12 shrink-0 items-center justify-between border-b border-line pr-2 pl-6">
          <p className="font-medium">{number}</p>
          <IconButton label="Close" onClick={() => void navigate(`/invoices${search}`)}>
            <X weight="bold" className="size-4" />
          </IconButton>
        </div>
        <div className="overflow-y-auto">{number ? <CaseView key={number} number={number} /> : null}</div>
      </Overlay>
    </>
  )
}

function Row({ invoice, onOpen }: { invoice: TrackedInvoice; onOpen: () => void }) {
  return (
    <tr
      onClick={onOpen}
      className="cursor-pointer border-b border-line transition-colors hover:bg-raised/50 max-md:grid max-md:grid-cols-[1fr_auto] max-md:gap-x-3 max-md:gap-y-2 max-md:px-5 max-md:py-3 md:h-15"
    >
      <td className="md:pl-6">
        <span className="flex items-center gap-3">
          <Avatar name={invoice.customer} />
          <span className="min-w-0">
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation()
                onOpen()
              }}
              className="block rounded text-left font-medium"
            >
              {invoice.customer}
            </button>
            <span className="block text-sm text-ink-3">{invoice.number}</span>
          </span>
        </span>
      </td>
      <td className="text-right tabular-nums md:pr-6">{formatMoney(invoice.balance)}</td>
      <td>
        <StatusPill status={invoice.status} />
      </td>
      <td className="max-md:order-last max-md:col-span-2 md:px-4">
        <Track invoice={invoice} />
      </td>
      <td className="text-sm text-ink-2 max-md:text-right md:pr-6">
        <NextStep invoice={invoice} />
      </td>
    </tr>
  )
}
