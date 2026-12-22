import type { Allocation, Invoice } from '@/api/types'

/** One invoice in the split, as a person edits it. */
export interface SplitRow {
  invoice: string
  due_on: string
  /** What is owed before this payment. */
  open: number
  cash: number
  reason: 'TDS' | 'Credit note'
  deducted: number
}

/** Every invoice the customer still owes, oldest first, plus any this payment already covers. */
export function toRows(invoices: Invoice[], slug: string, placed: Allocation[], isMatched: boolean): SplitRow[] {
  return invoices
    .filter((invoice) => invoice.customer_slug === slug)
    .map((invoice) => {
      const mine = placed.find((part) => part.invoice === invoice.number)
      const already = isMatched && mine ? mine.amount + mine.credit : 0
      return {
        invoice: invoice.number,
        due_on: invoice.due_on,
        open: (invoice.status === 'closed' ? 0 : invoice.balance) + already,
        cash: mine?.amount ?? 0,
        reason: mine?.credit_reason ?? ('TDS' as const),
        deducted: mine?.credit ?? 0,
      }
    })
    .filter((row) => row.open > 0)
    .toSorted((a, b) => a.due_on.localeCompare(b.due_on))
}

export const toAllocations = (rows: SplitRow[]): Allocation[] =>
  rows
    .filter((row) => row.cash > 0 || row.deducted > 0)
    .map((row) => ({ invoice: row.invoice, amount: row.cash, credit: row.deducted, credit_reason: row.deducted > 0 ? row.reason : null }))

export const leftOn = (row: SplitRow) => row.open - row.cash - row.deducted
export const cashIn = (rows: SplitRow[]) => rows.reduce((total, row) => total + row.cash, 0)

export function fillOldestFirst(rows: SplitRow[], amount: number): SplitRow[] {
  let left = amount
  return rows.map((row) => {
    const cash = Math.min(left, row.open)
    left -= cash
    return { ...row, cash, deducted: 0 }
  })
}

/** What stops this split from being saved, in words a person can act on. */
export function problemWith(rows: SplitRow[], amount: number, format: (amount: number) => string): string | null {
  const over = cashIn(rows) - amount
  if (over > 0) return `The split is ${format(over)} more than the payment.`
  const tooMuch = rows.find((row) => leftOn(row) < 0)
  return tooMuch ? `${tooMuch.invoice} only has ${format(tooMuch.open)} open.` : null
}
