import { ArrowRight, Check, X } from '@phosphor-icons/react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useSetAside } from '@/api/queries'
import type { BankPayment } from '@/api/types'
import { Avatar } from '@/components/ui/Avatar'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Mark } from '@/components/ui/Mark'
import { Pill } from '@/components/ui/Pill'
import { cx } from '@/lib/cx'
import { formatLongDate } from '@/lib/dates'
import { formatMoney } from '@/lib/format'
import type { Tone } from '@/lib/tones'
import { SplitEditor } from './SplitEditor'

function pillFor({ status, suggestion }: BankPayment): { label: string; tone: Tone } {
  if (status === 'matched') return { label: 'Matched', tone: 'green' }
  if (status === 'not_customer') return { label: 'Not a customer', tone: 'gray' }
  if (status === 'unidentified') return { label: 'Not known yet', tone: 'gray' }
  return suggestion?.strength === 'certain' ? { label: 'Waiting for your OK', tone: 'blue' } : { label: 'Needs you', tone: 'orange' }
}

export function Clues({ clues }: { clues: { supports: boolean; text: string }[] }) {
  return (
    <ul className="flex flex-col gap-2">
      {clues.map(({ supports, text }) => {
        const ClueIcon = supports ? Check : X
        return (
          <li key={text} className="flex gap-2.5 text-pretty">
            <ClueIcon aria-label={supports ? 'Fits' : 'Doesn’t fit'} weight="bold" className={cx('mt-1 size-3.5 shrink-0', supports ? 'text-green-ink' : 'text-orange-ink')} />
            <span className="text-ink-2">{text}</span>
          </li>
        )
      })}
    </ul>
  )
}

export function PaymentDetail({ payment, nextId }: { payment: BankPayment; nextId?: string }) {
  const { status, suggestion } = payment
  const [editing, setEditing] = useState(status === 'open' && suggestion?.strength !== 'not_customer')
  const setAside = useSetAside()
  const pill = pillFor(payment)

  return (
    <article className="mx-auto flex max-w-2xl flex-col gap-7 p-6 pb-12">
      <header>
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-3xl font-semibold tracking-tight tabular-nums">{formatMoney(payment.amount)}</h2>
          <Pill tone={pill.tone}>{pill.label}</Pill>
        </div>
        <p className="mt-3 font-mono text-sm break-words">{payment.narration}</p>
        <p className="mt-1 text-sm text-ink-2">
          {formatLongDate(payment.received_on)}
          {payment.reference ? `, ref ${payment.reference}` : ''}
        </p>
      </header>

      {suggestion ? (
        <section className="flex flex-col gap-3 border-t border-line pt-6">
          <div className="flex items-center gap-2.5">
            <Mark className="size-6" />
            <h3 className="font-semibold">What I found</h3>
          </div>
          <Clues clues={suggestion.clues} />
        </section>
      ) : null}

      <section className="flex flex-col gap-4 border-t border-line pt-6">
        {editing ? (
          <SplitEditor payment={payment} onCancel={status === 'open' ? undefined : () => setEditing(false)} />
        ) : (
          <>
            {status === 'matched' ? <SavedSplit payment={payment} /> : null}
            {status === 'unidentified' ? <p className="text-pretty">Nobody has claimed this yet. It stays here until you know who sent it.</p> : null}
            {status === 'not_customer' ? <p className="text-pretty">Kept out of collections. It isn’t from a customer.</p> : null}
            <div className="flex flex-wrap items-center gap-2">
              {status === 'open' ? (
                <Button variant="primary" className="h-9 px-4" disabled={setAside.isPending} onClick={() => setAside.mutate({ payment, status: 'not_customer' })}>
                  Yes, set it aside
                </Button>
              ) : (
                <Button disabled={setAside.isPending} onClick={() => setAside.mutate({ payment, status: 'open' })}>
                  Undo
                </Button>
              )}
              <Button onClick={() => setEditing(true)}>{status === 'open' ? 'No, it’s from a customer' : 'Change'}</Button>
              {status !== 'open' && nextId ? (
                <ButtonLink variant="primary" to={`/payments/${nextId}`} className="ml-auto">
                  Next payment
                  <ArrowRight weight="bold" className="size-4" />
                </ButtonLink>
              ) : null}
            </div>
          </>
        )}
      </section>
    </article>
  )
}

function SavedSplit({ payment }: { payment: BankPayment }) {
  return (
    <>
      <Link to={`/customers/${payment.customer_slug}`} className="flex items-center gap-3 self-start rounded-lg font-medium hover:underline">
        <Avatar name={payment.customer ?? '?'} size="sm" />
        {payment.customer}
      </Link>
      <ul className="divide-y divide-line rounded-xl border border-line">
        {payment.allocations.map((part) => (
          <li key={part.invoice} className="flex flex-wrap items-baseline gap-x-3 px-4 py-3">
            <Link to={`/invoices/${part.invoice}`} className="font-medium hover:underline">
              {part.invoice}
            </Link>
            {part.credit > 0 ? (
              <span className="text-sm text-ink-2">
                and {formatMoney(part.credit)} {part.credit_reason === 'TDS' ? 'TDS' : 'as a credit note'}
              </span>
            ) : null}
            <span className="ml-auto tabular-nums">{formatMoney(part.amount)}</span>
          </li>
        ))}
        {payment.advance > 0 ? (
          <li className="flex items-baseline gap-3 px-4 py-3">
            <span className="font-medium">Advance</span>
            <span className="text-sm text-ink-2">Kept for their next invoice</span>
            <span className="ml-auto tabular-nums">{formatMoney(payment.advance)}</span>
          </li>
        ) : null}
      </ul>
    </>
  )
}
