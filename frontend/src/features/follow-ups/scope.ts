import type { Invoice, Step } from '@/api/types'
import type { StartScope } from '@/app/ui'
import { daysBetween, formatDate, formatLongDate } from '@/lib/dates'

export type Eligibility =
  | { status: 'ready' }
  /** Left out for a good reason. It can still be included. */
  | { status: 'skipped'; reason: string }
  /** The agent would refuse, so it cannot be ticked. */
  | { status: 'blocked'; reason: string }

export function eligibilityOf(invoice: Invoice): Eligibility {
  const [promise] = invoice.promise
  switch (invoice.status) {
    case 'not_started':
      return { status: 'ready' }
    case 'no_reply':
      return { status: 'ready' }
    case 'promise_missed':
      return { status: 'skipped', reason: 'Their promised date has passed' }
    case 'disputed':
      return { status: 'skipped', reason: 'Disputed' }
    case 'confirming':
      return { status: 'skipped', reason: 'They say it is paid' }
    case 'unsure':
      return { status: 'skipped', reason: 'Waiting for a person' }
    case 'chasing':
      return { status: 'blocked', reason: 'Already being chased' }
    case 'promised':
      return { status: 'blocked', reason: promise ? `Promised by ${formatDate(promise.due_on)}` : 'Promised' }
    case 'opted_out':
      return { status: 'blocked', reason: 'Asked us to stop emailing' }
    case 'paid':
      return { status: 'blocked', reason: 'Paid' }
    case 'closed':
      return { status: 'blocked', reason: 'Closed' }
  }
}

const isOpen = (invoice: Invoice) => invoice.balance > 0 && invoice.status !== 'closed'
const LARGE = 300_000

export const groups: { id: string; label: string; test: (invoice: Invoice, now: number) => boolean }[] = [
  { id: 'ready', label: 'Not being chased yet', test: (invoice) => eligibilityOf(invoice).status === 'ready' },
  { id: 'over-30', label: 'More than 30 days overdue', test: (invoice, now) => isOpen(invoice) && daysBetween(invoice.due_on, now) > 30 },
  { id: 'large', label: 'More than ₹3 lakh open', test: (invoice) => isOpen(invoice) && invoice.balance > LARGE },
  { id: 'open', label: 'Everything still open', test: isOpen },
]

export function invoicesIn<T extends Invoice>(scope: StartScope, invoices: T[], now: number): T[] {
  switch (scope.type) {
    case 'invoice':
      return invoices.filter((invoice) => scope.numbers.includes(invoice.number))
    case 'customer':
      return invoices.filter((invoice) => invoice.customer_slug === scope.slug && isOpen(invoice))
    case 'group':
      return invoices.filter((invoice) => groups.find((group) => group.id === scope.id)?.test(invoice, now))
  }
}

/** The same words the agent fills in when it sends. */
export function fillTemplate(template: string, invoice: Invoice) {
  const values: Record<string, string> = {
    invoice_no: invoice.number,
    contact_name: invoice.contact_name,
    amount_inr: invoice.balance.toLocaleString('en-IN'),
    due_date: `${formatLongDate(invoice.due_on)} ${invoice.due_on.slice(0, 4)}`,
  }
  return template.replace(/\{(\w+)\}/g, (match, key: string) => values[key] ?? match)
}

export type Voice = 'softer' | 'standard' | 'firmer'

/** Other ways to say the three supplied emails. */
const voices: Record<string, Record<Exclude<Voice, 'standard'>, string>> = {
  Reminder: {
    softer:
      'Dear {contact_name},\n\nI hope you are well. This is a small note about invoice {invoice_no} for Rs {amount_inr}, which was due on {due_date}. It may already be on its way.\n\nIf not, could you please let us know when to expect it?\n\nThank you,\nAccounts Receivable',
    firmer:
      'Dear {contact_name},\n\nInvoice {invoice_no} for Rs {amount_inr} was due on {due_date} and has not been paid.\n\nPlease reply with the payment date.\n\nRegards,\nAccounts Receivable',
  },
  'Follow-up': {
    softer:
      'Dear {contact_name},\n\nWe are checking in on invoice {invoice_no} for Rs {amount_inr}, which was due on {due_date}. We have not heard back yet.\n\nIf anything is holding it up, please tell us and we will help sort it out.\n\nThank you,\nAccounts Receivable',
    firmer:
      'Dear {contact_name},\n\nWe wrote to you about invoice {invoice_no} for Rs {amount_inr}, due on {due_date}, and have had no payment or reply.\n\nPlease confirm the payment date by tomorrow, or tell us what is wrong with the invoice.\n\nRegards,\nAccounts Receivable',
  },
  'Final notice': {
    softer:
      'Dear {contact_name},\n\nInvoice {invoice_no} for Rs {amount_inr} has been open since {due_date}, and this is our last reminder by email.\n\nIf you need more time or want to talk it through, please reply and we will call you.\n\nThank you,\nAccounts Receivable',
    firmer:
      'Dear {contact_name},\n\nInvoice {invoice_no} for Rs {amount_inr} remains unpaid since {due_date}. This is our final notice. The matter now goes to our management.\n\nPlease pay in full, or reply today with the status.\n\nRegards,\nAccounts Receivable',
  },
}

/** Emails someone added themselves have no other voices. */
export function bodyIn(voice: Voice, step: Step, supplied: Step[]): string | undefined {
  if (voice === 'standard') return supplied.find((item) => item.name === step.name)?.body
  return voices[step.name]?.[voice]
}
