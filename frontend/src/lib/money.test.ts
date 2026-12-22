import { expect, it } from 'vitest'
import { forecast, promisedParts } from './money'

const base = { received: 0, claimed_amount: null, promise: [] }
const part = (due_on: string, amount: number | null = null) => ({ due_on, amount, is_estimate: false })

it('works out what "the rest" is', () => {
  const invoice = { ...base, status: 'promised' as const, balance: 38_470, promise: [part('2026-12-25', 20_000), part('2027-01-15')] }
  expect(promisedParts(invoice).map((item) => item.amount)).toEqual([20_000, 18_470])
})

it('never counts the same rupee twice', () => {
  const invoices = [
    { ...base, status: 'confirming' as const, balance: 370_900, claimed_amount: 200_000, promise: [part('2026-12-31')] },
    { ...base, status: 'promised' as const, balance: 100, promise: [part('2027-01-05')] },
    { ...base, status: 'promise_missed' as const, balance: 500, promise: [part('2026-12-24')] },
    { ...base, status: 'paid' as const, balance: 0, received: 40_670 },
  ]
  expect(forecast(invoices, '2026-12-31')).toEqual({ received: 40_670, claimed: 200_000, promised: 170_900, total: 411_570 })
})
