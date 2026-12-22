import { usePlaybook } from '@/api/queries'
import type { TrackedInvoice } from '@/api/types'
import { useBusinessNow } from '@/lib/clock'
import { formatAhead, formatDate } from '@/lib/dates'

/** What happens next on an invoice, and when. */
export function NextStep({ invoice }: { invoice: TrackedInvoice }) {
  const now = useBusinessNow()
  const playbook = usePlaybook(invoice.customer_slug)
  if (invoice.status === 'not_started') return 'Ready to start'
  if (!invoice.next_at || !invoice.next_timer || now === null) {
    return invoice.status === 'paid' ? 'Done' : invoice.status === 'closed' ? 'Closed' : 'Waiting for a person'
  }
  if (invoice.next_timer === 'check_promise') {
    const [due] = invoice.promise
    return due ? `Payment due ${formatDate(due.due_on)}` : 'Payment due'
  }
  const step = playbook?.steps[invoice.steps_sent]
  const what = invoice.next_timer === 'flag_silence' || !step ? 'Goes to a person' : step.name
  return `${what} ${formatAhead(Date.parse(invoice.next_at) - now)}`
}
