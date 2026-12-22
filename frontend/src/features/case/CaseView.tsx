import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useBankFor, useChangeContact, useInvoice } from '@/api/queries'
import type { InvoiceDetail, Moment, PromisePart, Statement } from '@/api/types'
import { Track } from '@/components/charts/Track'
import { StatusPill } from '@/components/StatusPill'
import { Avatar } from '@/components/ui/Avatar'
import { Button } from '@/components/ui/Button'
import { useBusinessNow } from '@/lib/clock'
import { daysBetween, formatDate, formatLongDate } from '@/lib/dates'
import { formatMoney, plural } from '@/lib/format'
import { ActionPanel } from './ActionPanel'
import { History } from './History'
import { InTheBank } from './InTheBank'
import { PlayCustomer } from './PlayCustomer'
import { ReplyCard } from './ReplyCard'

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-3 font-semibold">{title}</h3>
      {children}
    </section>
  )
}

/** Everything about one invoice: what is needed, what was said, and how it got here. */
export function CaseView({ number }: { number: string }) {
  const { data: invoice, error } = useInvoice(number)
  const inTheBank = Boolean(useBankFor(number).data?.length)
  if (error) return <p className="p-8 text-ink-2">{error.message}</p>
  if (!invoice) return <CaseSkeleton />

  const last = invoice.conversation.at(-1)
  const earlier = invoice.conversation.slice(0, -1)
  const understood = invoice.conversation.findLast((reply) => reply.statement)?.statement ?? null

  return (
    <article className="mx-auto flex max-w-3xl flex-col gap-7 p-6 pb-12">
      <Header invoice={invoice} />
      <div className="flex flex-col gap-4">
        <div>
          <p className="text-lg text-pretty">{invoice.reason}.</p>
          <Facts invoice={invoice} statement={understood} />
        </div>
        <InTheBank invoice={invoice} />
        <ActionPanel key={invoice.number} invoice={invoice} statement={understood} secondary={inTheBank && invoice.balance > 0} />
      </div>
      {last ? (
        <Section title="What the customer said">
          <div className="flex flex-col gap-3">
            <ReplyCard reply={last} statement={last.statement} />
            {last.status === 'waiting' ? <Reading until={last.read_again_at} /> : null}
            {last.statement ? (
              <Link to={`/replies/${last.id}`} className="self-start text-sm text-ink-2 underline underline-offset-3 hover:text-ink">
                {last.corrected ? 'Corrected by you' : 'Correct this'}
              </Link>
            ) : null}
            <NewContact invoice={invoice} statement={last.statement} />
            {last.also_about.length > 0 ? (
              <p className="text-sm text-ink-2">
                The same email is about{' '}
                {last.also_about.map((other, index) => (
                  <span key={other}>
                    {index ? ', ' : ''}
                    <Link to={`/invoices/${other}`} className="font-medium text-ink underline decoration-line-strong underline-offset-3 hover:decoration-ink">
                      {other}
                    </Link>
                  </span>
                ))}
                .
              </p>
            ) : null}
          </div>
        </Section>
      ) : null}
      {earlier.length > 0 ? (
        <Section title="Earlier replies">
          <div className="flex flex-col gap-3">
            {earlier.toReversed().map((reply) => (
              <ReplyCard key={reply.id} reply={reply} statement={reply.statement} />
            ))}
          </div>
        </Section>
      ) : null}
      <PlayCustomer key={`play${invoice.number}`} invoice={invoice} />
      {invoice.chasing_since ? (
        <Section title={invoice.cycle > 1 ? `The chase, round ${invoice.cycle}` : 'The chase'}>
          <Track invoice={invoice} large />
        </Section>
      ) : null}
      {invoice.events.length > 0 ? (
        <Section title="History">
          <History invoice={invoice} />
        </Section>
      ) : null}
      {invoice.other_invoices.length > 0 ? (
        <Section title={`Other invoices for ${invoice.customer}`}>
          <ul className="divide-y divide-line rounded-xl border border-line">
            {invoice.other_invoices.map((other) => (
              <li key={other.number}>
                <Link to={`/invoices/${other.number}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 transition-colors hover:bg-raised/50">
                  <span className="font-medium">{other.number}</span>
                  <span className="ml-auto tabular-nums">{formatMoney(other.balance)}</span>
                  <StatusPill status={other.status} />
                </Link>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </article>
  )
}

/** Shown from the moment the email arrives until the agent has read it. */
function Reading({ until }: { until: Moment | null }) {
  const minutes = until ? Math.ceil((new Date(until).getTime() - Date.now()) / 60_000) : 0
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-ink-2">
      <span aria-hidden className="size-2 animate-pulse rounded-full bg-blue" />
      {minutes > 0 ? `Received. The agent will read it in about ${plural(minutes, 'minute')}` : 'The agent is reading this'}
    </p>
  )
}

function Header({ invoice }: { invoice: InvoiceDetail }) {
  const now = useBusinessNow()
  const overdue = now === null ? 0 : daysBetween(invoice.due_on, now)
  const partly = invoice.balance > 0 && invoice.balance < invoice.amount
  return (
    <header className="flex flex-wrap items-start gap-4">
      <Avatar name={invoice.customer} size="lg" />
      <div className="min-w-0 flex-1">
        <h2 className="text-xl font-semibold tracking-tight">{invoice.customer}</h2>
        <p className="text-ink-2">
          {invoice.number}, due {formatDate(invoice.due_on)}
          {invoice.balance > 0 && overdue > 0 ? `, ${plural(overdue, 'day')} overdue` : ''}
        </p>
      </div>
      <div className="text-right">
        <p className="text-2xl font-semibold tracking-tight tabular-nums">{formatMoney(invoice.balance || invoice.amount)}</p>
        <p className="mt-1 flex items-center justify-end gap-2 text-sm text-ink-2">
          {partly ? `left of ${formatMoney(invoice.amount)}` : null}
          <StatusPill status={invoice.status} />
        </p>
      </div>
    </header>
  )
}

const describe = (part: PromisePart, everything: boolean) =>
  `${part.amount ? formatMoney(part.amount) : everything ? 'Everything' : 'The rest'} by ${part.is_estimate ? 'about ' : ''}${formatLongDate(part.due_on)}`

/** The details worth copying into a bank search or a reply. */
function Facts({ invoice, statement }: { invoice: InvoiceDetail; statement: Statement | null }) {
  const everything = invoice.promise.length === 1 && invoice.status !== 'confirming'
  const facts = [
    invoice.promise.length > 0 && { label: 'Promised', value: invoice.promise.map((part) => describe(part, everything)).join(', then ') },
    invoice.status === 'confirming' && invoice.claimed_amount && { label: 'They say they paid', value: formatMoney(invoice.claimed_amount) },
    invoice.status === 'confirming' && statement?.payment_reference && { label: 'Reference', value: statement.payment_reference },
    statement?.depends_on && { label: 'Depends on', value: statement.depends_on },
  ].filter((fact) => Boolean(fact)) as { label: string; value: string }[]
  if (facts.length === 0) return null
  return (
    <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-5 gap-y-1">
      {facts.map((fact) => (
        <div key={fact.label} className="contents">
          <dt className="text-ink-2">{fact.label}</dt>
          <dd className="font-medium break-words">{fact.value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** The agent never switches address by itself. A person checks first, because that is how invoice fraud starts. */
function NewContact({ invoice, statement }: { invoice: InvoiceDetail; statement: Statement | null }) {
  const change = useChangeContact()
  const found = statement?.new_contact
  if (!found) return null
  const isEmail = /^\S+@\S+\.\S+$/.test(found)
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line px-4 py-3">
      <p className="min-w-0 flex-1 text-pretty">
        New contact: <span className="font-medium break-words">{found}</span>
        <span className="block text-sm text-ink-2">Emails still go to {invoice.email}. Check with the customer before you change it.</span>
      </p>
      {isEmail && found.toLowerCase() !== invoice.email ? (
        <Button disabled={change.isPending} onClick={() => change.mutate({ number: invoice.number, email: found })}>
          Use this address
        </Button>
      ) : null}
    </div>
  )
}

function CaseSkeleton() {
  return (
    <div aria-hidden className="mx-auto flex max-w-3xl animate-pulse flex-col gap-6 p-6">
      <div className="flex gap-4">
        <span className="size-14 rounded-xl bg-raised" />
        <span className="flex flex-1 flex-col gap-2 pt-1">
          <span className="h-5 w-48 rounded bg-raised" />
          <span className="h-4 w-32 rounded bg-raised" />
        </span>
      </div>
      <span className="h-24 rounded-xl bg-raised" />
      <span className="h-32 rounded-xl bg-raised" />
    </div>
  )
}
