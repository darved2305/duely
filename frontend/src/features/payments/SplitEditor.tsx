import { useState } from 'react'
import { useInvoices, useMatch, useSetAside } from '@/api/queries'
import type { BankPayment } from '@/api/types'
import { RememberBox } from '@/components/RememberBox'
import { Button } from '@/components/ui/Button'
import { MoneyInput, Select } from '@/components/ui/Field'
import { cx } from '@/lib/cx'
import { formatDate } from '@/lib/dates'
import { formatMoney } from '@/lib/format'
import { cashIn, fillOldestFirst, leftOn, problemWith, type SplitRow, toAllocations, toRows } from './split'

/** Say who paid and what it is for. Starts from what the agent found. */
export function SplitEditor({ payment, onCancel }: { payment: BankPayment; onCancel?: () => void }) {
  const invoices = useInvoices().data
  if (!invoices) return null
  return <Editor payment={payment} invoices={invoices} onCancel={onCancel} />
}

function Editor({ payment, invoices, onCancel }: { payment: BankPayment; invoices: NonNullable<ReturnType<typeof useInvoices>['data']>; onCancel?: () => void }) {
  const match = useMatch()
  const setAside = useSetAside()
  const isMatched = payment.status === 'matched'
  const suggested = payment.customer_slug ?? payment.suggestion?.customer_slug ?? ''
  const placed = isMatched ? payment.allocations : (payment.suggestion?.allocations ?? [])
  const [customer, setCustomer] = useState(suggested)
  const [rows, setRows] = useState(() => toRows(invoices, suggested, placed, isMatched))
  const [remember, setRemember] = useState(true)

  const names = [...new Map(invoices.map((invoice) => [invoice.customer_slug, invoice.customer]))].toSorted((a, b) => a[1].localeCompare(b[1]))
  const name = names.find(([slug]) => slug === customer)?.[1] ?? ''
  const problem = problemWith(rows, payment.amount, formatMoney)
  const busy = match.isPending || setAside.isPending
  /* Worth remembering only when the bank's name alone did not settle it. */
  const lesson = customer && payment.sender && payment.suggestion?.strength !== 'certain' && !isMatched ? `“${payment.sender}” on the bank statement is ${name}` : null

  const pickCustomer = (slug: string) => {
    setCustomer(slug)
    const fresh = toRows(invoices, slug, slug === suggested ? placed : [], isMatched)
    setRows(slug === suggested ? fresh : fillOldestFirst(fresh, payment.amount))
  }
  const update = (number: string, change: Partial<SplitRow>) => setRows(rows.map((row) => (row.invoice === number ? { ...row, ...change } : row)))

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex min-w-60 flex-1 flex-col gap-1.5">
          <span className="text-sm text-ink-2">Paid by</span>
          <Select value={customer} onChange={(event) => pickCustomer(event.target.value)}>
            <option value="" disabled>
              Choose a customer
            </option>
            {names.map(([slug, label]) => (
              <option key={slug} value={slug}>
                {label}
              </option>
            ))}
          </Select>
        </label>
        {rows.length > 1 ? (
          <Button className="h-9" onClick={() => setRows(fillOldestFirst(rows, payment.amount))}>
            Fill oldest first
          </Button>
        ) : null}
      </div>
      {customer && rows.length > 0 ? (
        <ul className="divide-y divide-line rounded-xl border border-line">
          {rows.map((row) => (
            <Row key={row.invoice} row={row} onChange={(change) => update(row.invoice, change)} />
          ))}
        </ul>
      ) : null}
      {customer ? <Tally rows={rows} amount={payment.amount} customer={name} /> : null}
      {lesson ? <RememberBox text={lesson} checked={remember} onChange={setRemember} /> : null}
      {problem ? (
        <p role="alert" className="text-red-ink">
          {problem}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="primary"
          className="h-9 px-4"
          disabled={!customer || problem !== null || busy}
          onClick={() => match.mutate({ payment, customer, allocations: toAllocations(rows), remember: Boolean(lesson) && remember })}
        >
          Confirm match
        </Button>
        {onCancel ? (
          <Button variant="quiet" className="h-9" onClick={onCancel}>
            Cancel
          </Button>
        ) : (
          <>
            <Button variant="quiet" className="h-9" disabled={busy} onClick={() => setAside.mutate({ payment, status: 'unidentified' })}>
              I don’t know yet
            </Button>
            <Button variant="quiet" className="h-9" disabled={busy} onClick={() => setAside.mutate({ payment, status: 'not_customer' })}>
              Not from a customer
            </Button>
          </>
        )}
      </div>
    </div>
  )
}

function Row({ row, onChange }: { row: SplitRow; onChange: (change: Partial<SplitRow>) => void }) {
  const left = leftOn(row)
  const touched = row.cash > 0 || row.deducted > 0
  return (
    <li className="grid items-end gap-3 px-4 py-3.5 sm:grid-cols-[1fr_16rem] lg:grid-cols-[1fr_8rem_16rem]">
      <div className="sm:col-span-2 lg:col-span-1">
        <p className="font-medium">{row.invoice}</p>
        <p className="text-sm text-ink-2 tabular-nums">
          {formatMoney(row.open)} open, due {formatDate(row.due_on)}
        </p>
        <p className={cx('text-sm tabular-nums', left < 0 ? 'text-red-ink' : 'text-ink-2')}>
          {left < 0 ? `${formatMoney(-left)} too much` : touched ? (left === 0 ? 'Closes this invoice' : `${formatMoney(left)} stays open`) : 'Not included'}
        </p>
      </div>
      <label className="flex flex-col gap-1">
        <span className="text-xs text-ink-2">From this payment</span>
        <MoneyInput value={row.cash} onChange={(cash) => onChange({ cash })} aria-label={`From this payment to ${row.invoice}`} />
      </label>
      <div className="flex flex-col gap-1">
        <span className="text-xs text-ink-2">Deducted</span>
        <span className="flex gap-1.5">
          <Select className="w-32 shrink-0" aria-label={`Why ${row.invoice} was paid short`} value={row.reason} onChange={(event) => onChange({ reason: event.target.value as SplitRow['reason'] })}>
            <option>TDS</option>
            <option>Credit note</option>
          </Select>
          <MoneyInput value={row.deducted} onChange={(deducted) => onChange({ deducted })} aria-label={`Deducted from ${row.invoice}`} />
        </span>
      </div>
    </li>
  )
}

function Tally({ rows, amount, customer }: { rows: SplitRow[]; amount: number; customer: string }) {
  const used = cashIn(rows)
  const left = amount - used
  return (
    <div>
      <div className="hatch flex h-3 gap-0.5 overflow-hidden rounded-full border border-line">
        {rows
          .filter((row) => row.cash > 0)
          .map((row) => (
            <span
              key={row.invoice}
              title={`${row.invoice}: ${formatMoney(row.cash)}`}
              className={cx('h-full transition-[width] duration-200', left < 0 ? 'bg-red' : 'bg-green')}
              style={{ width: `${(row.cash / Math.max(amount, used)) * 100}%` }}
            />
          ))}
      </div>
      <p className="mt-2 text-sm text-ink-2 tabular-nums">
        {formatMoney(used)} of {formatMoney(amount)} placed.
        {left > 0 ? ` The other ${formatMoney(left)} will be kept as an advance for ${customer}.` : ''}
      </p>
    </div>
  )
}
