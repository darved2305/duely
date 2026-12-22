import { Checks } from '@phosphor-icons/react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { useMatchCertain, usePayments } from '@/api/queries'
import type { BankPayment } from '@/api/types'
import { pages } from '@/app/pages'
import { ListGroup, ListRow } from '@/components/layout/ListGroup'
import { PageHeader } from '@/components/layout/PageHeader'
import { SplitView } from '@/components/layout/SplitView'
import { Avatar } from '@/components/ui/Avatar'
import { Button } from '@/components/ui/Button'
import { Empty } from '@/components/ui/Empty'
import { type TabItem, Tabs } from '@/components/ui/Tabs'
import { formatDate } from '@/lib/dates'
import { formatMoney, plural } from '@/lib/format'
import { PaymentDetail } from './PaymentDetail'

type Filter = 'all' | 'open' | 'matched' | 'aside'

const isIn = (payment: BankPayment, filter: Filter) => {
  if (filter === 'all') return true
  if (filter === 'aside') return payment.status === 'unidentified' || payment.status === 'not_customer'
  return payment.status === filter
}

const strengths = ['certain', 'likely', 'unknown', 'not_customer']
const rank = (payment: BankPayment) => strengths.indexOf(payment.suggestion?.strength ?? 'not_customer')

export function PaymentsPage() {
  const { data: payments, error } = usePayments()
  const { id } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const matchCertain = useMatchCertain()
  if (error) return <Empty title="Payments could not be loaded">{error.message}</Empty>
  if (!payments) return null

  const filter = (params.get('show') as Filter | null) ?? 'all'
  const search = filter === 'all' ? '' : `?show=${filter}`
  const shown = payments.filter((payment) => isIn(payment, filter))
  const open = shown.filter((payment) => payment.status === 'open').toSorted((a, b) => rank(a) - rank(b) || b.amount - a.amount)
  const certain = open.filter((payment) => payment.suggestion?.strength === 'certain')
  const unclear = open.filter((payment) => payment.suggestion?.strength !== 'certain')
  const current = payments.find((payment) => payment.id === id) ?? open[0] ?? shown[0]
  const next = open.find((payment) => payment !== current)
  const count = (value: Filter) => payments.filter((payment) => isIn(payment, value)).length
  const tabs: TabItem<Filter>[] = [
    { value: 'all', label: 'All', count: count('all') },
    { value: 'open', label: 'Needs you', count: count('open') },
    { value: 'matched', label: 'Matched', count: count('matched') },
    { value: 'aside', label: 'Set aside', count: count('aside') },
  ]
  const group = (title: string, items: BankPayment[]) => (
    <ListGroup title={title} count={items.length}>
      {items.map((payment) => (
        <Row key={payment.id} payment={payment} active={payment === current} search={search} />
      ))}
    </ListGroup>
  )

  return (
    <>
      <PageHeader title="Payments" icon={pages.payments.icon} detail={`${plural(payments.length, 'payment')} on the bank statement`}>
        {certain.length > 0 ? (
          <Button variant="primary" disabled={matchCertain.isPending} onClick={() => matchCertain.mutate()}>
            <Checks weight="bold" className="size-4" />
            Match the {certain.length} I’m certain about
          </Button>
        ) : null}
      </PageHeader>
      <Tabs label="Payment status" items={tabs} value={filter} onChange={(value) => void navigate(value === 'all' ? '/payments' : `/payments?show=${value}`)} />
      <SplitView
        label="Payments"
        backTo={`/payments${search}`}
        showDetail={Boolean(id)}
        list={
          shown.length === 0 ? (
            <Empty title="Nothing here">There are no payments in this list.</Empty>
          ) : (
            <>
              {group('Certain, waiting for your OK', certain)}
              {group('Needs you to look', unclear)}
              {group('Matched', shown.filter((payment) => payment.status === 'matched'))}
              {group('Set aside', shown.filter((payment) => isIn(payment, 'aside')))}
            </>
          )
        }
        detail={current ? <PaymentDetail key={`${current.id}${current.version}`} payment={current} nextId={next?.id} /> : null}
      />
    </>
  )
}

function Row({ payment, active, search }: { payment: BankPayment; active: boolean; search: string }) {
  const { suggestion, status } = payment
  const name = payment.customer ?? (suggestion?.customer ? (suggestion.strength === 'certain' ? suggestion.customer : `${suggestion.customer}?`) : null)
  const unknown = status === 'not_customer' || suggestion?.strength === 'not_customer' ? 'Not a customer' : 'Unknown sender'
  const detail = suggestion?.summary ?? (payment.allocations.map((part) => part.invoice).join(', ') || payment.narration)
  return (
    <ListRow to={`/payments/${payment.id}${search}`} active={active}>
      <Avatar name={name ?? '?'} />
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-2">
          <span className="truncate font-medium">{name ?? unknown}</span>
          <span className="shrink-0 font-medium tabular-nums">{formatMoney(payment.amount)}</span>
        </span>
        <span className="flex items-baseline justify-between gap-2 text-sm">
          <span className="truncate text-ink-2">{detail}</span>
          <span className="shrink-0 text-ink-3 tabular-nums">{formatDate(payment.received_on)}</span>
        </span>
      </span>
    </ListRow>
  )
}
