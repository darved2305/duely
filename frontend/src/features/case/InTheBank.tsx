import { Bank } from '@phosphor-icons/react'
import { useBankFor, useMatch } from '@/api/queries'
import type { Invoice } from '@/api/types'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Clues } from '@/features/payments/PaymentDetail'
import { formatLongDate } from '@/lib/dates'
import { formatMoney, joinList } from '@/lib/format'

/** When a customer says "paid", this shows whether the money is really there. */
export function InTheBank({ invoice }: { invoice: Invoice }) {
  const payments = useBankFor(invoice.number).data ?? []
  const match = useMatch()
  if (invoice.balance <= 0) return null
  if (payments.length === 0) {
    return invoice.status === 'confirming' ? <p className="text-sm text-ink-2">No bank payment looks like this one yet.</p> : null
  }
  return payments.map((payment) => {
    const { suggestion } = payment
    if (!suggestion?.customer_slug) return null
    const others = suggestion.allocations.map((part) => part.invoice).filter((number) => number !== invoice.number)
    return (
      <section key={payment.id} className="rounded-xl border border-line p-4">
        <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
          <Bank weight="fill" className="mt-0.5 size-5 text-green" />
          <h3 className="font-semibold">{suggestion.strength === 'certain' ? 'This money is in the bank' : 'This may be the money'}</h3>
          <span className="ml-auto font-semibold tabular-nums">{formatMoney(payment.amount)}</span>
        </div>
        <p className="mt-1 mb-3 text-sm break-words text-ink-2">
          {formatLongDate(payment.received_on)}, {payment.narration}
        </p>
        <Clues clues={suggestion.clues} />
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            variant="primary"
            disabled={match.isPending}
            onClick={() => match.mutate({ payment, customer: suggestion.customer_slug ?? '', allocations: suggestion.allocations })}
          >
            {others.length ? `Match it to ${joinList([invoice.number, ...others])}` : 'Match this payment'}
          </Button>
          <ButtonLink to={`/payments/${payment.id}`}>Look closer</ButtonLink>
        </div>
      </section>
    )
  })
}
