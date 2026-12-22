import type { Day, Invoice } from '@/api/types'

type Owed = Pick<Invoice, 'status' | 'balance' | 'received' | 'claimed_amount' | 'promise'>

/** Each promised payment with a real amount. "The rest" is whatever the other parts and a claimed payment leave. */
export function promisedParts(invoice: Owed): { due_on: Day; amount: number }[] {
  const claimed = invoice.status === 'confirming' ? (invoice.claimed_amount ?? 0) : 0
  const stated = invoice.promise.reduce((sum, part) => sum + (part.amount ?? 0), 0)
  const rest = Math.max(invoice.balance - claimed - stated, 0)
  return invoice.promise.map((part) => ({ due_on: part.due_on, amount: part.amount ?? rest })).filter((part) => part.amount > 0)
}

/** What should be in the bank by a date: received already, said to be paid, and promised by then. */
export function forecast(invoices: Owed[], by: Day) {
  const received = invoices.reduce((sum, invoice) => sum + invoice.received, 0)
  const claimed = invoices.reduce((sum, invoice) => sum + (invoice.status === 'confirming' ? (invoice.claimed_amount ?? 0) : 0), 0)
  const promised = invoices
    .filter((invoice) => invoice.status === 'promised' || invoice.status === 'confirming')
    .flatMap(promisedParts)
    .filter((part) => part.due_on <= by)
    .reduce((sum, part) => sum + part.amount, 0)
  return { received, claimed, promised, total: received + claimed + promised }
}
