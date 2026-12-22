import { Play } from '@phosphor-icons/react'
import { motion } from 'motion/react'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { useCustomer, useStartChasing } from '@/api/queries'
import { Track } from '@/components/charts/Track'
import { StatusPill } from '@/components/StatusPill'
import { Avatar } from '@/components/ui/Avatar'
import { Button } from '@/components/ui/Button'
import { Empty } from '@/components/ui/Empty'
import { formatDate } from '@/lib/dates'
import { formatMoney, joinList, plural } from '@/lib/format'
import { promisedParts } from '@/lib/money'

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-3 font-semibold">{title}</h2>
      {children}
    </section>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-sm text-ink-2">{label}</dt>
      <dd className="break-words">{children}</dd>
    </div>
  )
}

export function CustomerPage() {
  const { slug } = useParams()
  const { data: customer, error } = useCustomer(slug)
  const start = useStartChasing()
  if (error) return <Empty title="This customer could not be loaded">{error.message}</Empty>
  if (!customer) return null

  const { invoices, replies } = customer
  const total = (pick: 'amount' | 'balance' | 'received' | 'credited') => invoices.reduce((sum, invoice) => sum + invoice[pick], 0)
  const waiting = invoices.filter((invoice) => invoice.status === 'not_started').map((invoice) => invoice.number)
  const promises = invoices
    .filter((invoice) => invoice.status === 'promised' || invoice.status === 'confirming')
    .flatMap((invoice) => promisedParts(invoice).map((part) => ({ ...part, number: invoice.number })))
    .toSorted((a, b) => a.due_on.localeCompare(b.due_on))

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto grid max-w-5xl gap-8 p-6 pb-12 lg:grid-cols-[220px_1fr]">
        <aside className="flex flex-col gap-6">
          <div>
            <Avatar name={customer.name} size="lg" />
            <h1 className="mt-4 text-xl font-semibold">{customer.name}</h1>
          </div>
          {waiting.length > 0 ? (
            <Button variant="primary" className="self-start" disabled={start.isPending} onClick={() => start.mutate({ invoices: waiting })}>
              <Play weight="fill" className="size-3.5" />
              Chase {plural(waiting.length, 'invoice')}
            </Button>
          ) : null}
          <dl className="flex flex-col gap-4">
            <Fact label="Contact">{customer.contact_name}</Fact>
            <Fact label="Email">{customer.email}</Fact>
            {customer.stopped ? <Fact label="Emails">Stopped, because they asked us to</Fact> : null}
          </dl>
        </aside>
        <div className="flex min-w-0 flex-col gap-8">
          <section>
            <p className="text-ink-2">Still owes</p>
            <p className="mt-1 text-4xl font-semibold tracking-tight tabular-nums">{formatMoney(total('balance'))}</p>
            <div className="hatch my-4 h-3 overflow-hidden rounded-full border border-line">
              <motion.div className="h-full bg-green" initial={false} animate={{ width: `${(1 - total('balance') / total('amount')) * 100}%` }} />
            </div>
            <p className="text-ink-2">
              {formatMoney(total('received'))} received of {formatMoney(total('amount'))} billed.
              {total('credited') > 0 ? ` ${formatMoney(total('credited'))} credited or written off.` : ''}
            </p>
          </section>
          <Section title="Invoices">
            <ul className="divide-y divide-line rounded-xl border border-line">
              {invoices.map((invoice) => (
                <li key={invoice.number}>
                  <Link to={`/invoices/${invoice.number}`} className="flex flex-col gap-2 px-4 py-3 transition-colors hover:bg-raised/50">
                    <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
                      <span className="font-medium">{invoice.number}</span>
                      <span className="text-sm text-ink-2">Due {formatDate(invoice.due_on)}</span>
                      <span className="ml-auto tabular-nums">{formatMoney(invoice.balance)}</span>
                      <StatusPill status={invoice.status} />
                    </span>
                    <Track invoice={invoice} />
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
          {promises.length > 0 ? (
            <Section title="Promised">
              <ul className="divide-y divide-line border-y border-line">
                {promises.map((promise) => (
                  <li key={promise.number + promise.due_on} className="flex gap-4 py-2.5">
                    <span className="w-16 tabular-nums">{formatDate(promise.due_on)}</span>
                    <span className="text-ink-2">{promise.number}</span>
                    <span className="ml-auto tabular-nums">{formatMoney(promise.amount)}</span>
                  </li>
                ))}
              </ul>
            </Section>
          ) : null}
          <Section title="What they wrote">
            {replies.length === 0 ? (
              <p className="text-ink-2">No replies yet.</p>
            ) : (
              <ul className="divide-y divide-line border-y border-line">
                {replies.map((reply) => (
                  <li key={reply.id} className="py-3">
                    <span className="flex justify-between gap-4 text-sm text-ink-2">
                      <span>{joinList(reply.statements.map((statement) => statement.invoice_no)) || 'Waiting to be read'}</span>
                      <time className="tabular-nums">{formatDate(reply.at)}</time>
                    </span>
                    <p className="text-pretty">“{reply.text}”</p>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        </div>
      </div>
    </div>
  )
}
