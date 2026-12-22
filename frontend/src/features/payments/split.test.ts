import { expect, it } from 'vitest'
import type { Invoice } from '@/api/types'
import { cashIn, fillOldestFirst, problemWith, toAllocations, toRows } from './split'

const invoice = (number: string, balance: number, due_on: string, status = 'chasing') => ({ number, balance, due_on, status, customer_slug: 'a' }) as Invoice
const show = (amount: number) => `₹${amount}`

it('lists what is owed, oldest first, and leaves out what is finished', () => {
  const rows = toRows([invoice('B', 200, '2026-11-20'), invoice('A', 100, '2026-11-10'), invoice('C', 50, '2026-10-01', 'closed')], 'a', [], false)
  expect(rows.map((row) => row.invoice)).toEqual(['A', 'B'])
})

it('counts a payment that is already matched as still open while it is edited', () => {
  const placed = [{ invoice: 'A', amount: 98, credit: 2, credit_reason: 'TDS' as const }]
  const [row] = toRows([invoice('A', 0, '2026-11-10', 'paid')], 'a', placed, true)
  expect(row).toMatchObject({ open: 100, cash: 98, deducted: 2 })
  expect(toAllocations(row ? [row] : [])).toEqual(placed)
})

it('fills the oldest first and never more than there is', () => {
  const rows = fillOldestFirst(toRows([invoice('A', 100, '2026-11-10'), invoice('B', 200, '2026-11-20')], 'a', [], false), 150)
  expect(rows.map((row) => row.cash)).toEqual([100, 50])
  expect(cashIn(rows)).toBe(150)
  expect(problemWith(rows, 150, show)).toBeNull()
  expect(problemWith(rows, 140, show)).toBe('The split is ₹10 more than the payment.')
})

it('refuses more than an invoice owes', () => {
  const rows = toRows([invoice('A', 100, '2026-11-10')], 'a', [], false).map((row) => ({ ...row, cash: 100, deducted: 5 }))
  expect(problemWith(rows, 500, show)).toBe('A only has ₹100 open.')
})
