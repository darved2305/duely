import { PencilSimple } from '@phosphor-icons/react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useReply } from '@/api/queries'
import { StatusPill } from '@/components/StatusPill'
import { Avatar } from '@/components/ui/Avatar'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Mark } from '@/components/ui/Mark'
import { Pill } from '@/components/ui/Pill'
import { StrayReply } from '@/features/attention/StrayReply'
import { ReplyCard } from '@/features/case/ReplyCard'
import { formatMoney } from '@/lib/format'
import { claimLabels, claimTones } from '@/lib/statuses'
import { CorrectReading } from './CorrectReading'

export function ReplyDetail({ id }: { id: string }) {
  const { data: reply, error } = useReply(id)
  const [correcting, setCorrecting] = useState(false)
  if (error) return <p className="p-8 text-ink-2">{error.message}</p>
  if (!reply) return null
  if (reply.status === 'unmatched') return <StrayReply reply={reply} />

  const [first] = reply.waiting
  return (
    <article className="mx-auto flex max-w-3xl flex-col gap-7 p-6 pb-12">
      <header className="flex items-center gap-4">
        <Avatar name={reply.customer ?? '?'} size="lg" />
        <div className="min-w-0">
          <h2 className="text-xl font-semibold tracking-tight">
            {reply.customer_slug ? (
              <Link to={`/customers/${reply.customer_slug}`} className="hover:underline">
                {reply.customer}
              </Link>
            ) : (
              reply.from
            )}
          </h2>
          <p className="truncate text-ink-2">{reply.subject}</p>
        </div>
      </header>
      <ReplyCard reply={reply} statement={reply.statements[0]} />
      <section className="flex flex-col gap-3">
        <div className="flex items-center gap-2.5">
          <Mark className="size-6" />
          <h3 className="font-semibold">{reply.corrected ? 'What it means, corrected by you' : 'What I understood'}</h3>
        </div>
        {reply.status === 'waiting' ? <p className="text-ink-2">I’m reading it now.</p> : null}
        {reply.status !== 'waiting' && reply.statements.length === 0 ? <p className="text-ink-2">I could not read this one safely, so I left it for you.</p> : null}
        {reply.statements.length > 0 ? (
          <ul className="divide-y divide-line rounded-xl border border-line">
            {reply.statements.map((statement) => (
              <li key={statement.invoice_no} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
                <Link to={`/invoices/${statement.invoice_no}`} className="font-medium hover:underline">
                  {statement.invoice_no}
                </Link>
                <span className="min-w-52 flex-1 text-pretty text-ink-2">{statement.summary}</span>
                <Pill tone={claimTones[statement.kind]}>{claimLabels[statement.kind]}</Pill>
              </li>
            ))}
          </ul>
        ) : null}
        {correcting ? (
          <CorrectReading reply={reply} onDone={() => setCorrecting(false)} />
        ) : reply.invoices.length > 0 && reply.status !== 'waiting' ? (
          <Button className="self-start" onClick={() => setCorrecting(true)}>
            <PencilSimple weight="fill" className="size-4" />
            {reply.statements.length ? 'That’s not right' : 'Tell the agent what it means'}
          </Button>
        ) : null}
      </section>
      {reply.invoices.length > 0 ? (
        <section>
          <h3 className="mb-3 font-semibold">Where it stands now</h3>
          <ul className="divide-y divide-line rounded-xl border border-line">
            {reply.invoices.map((invoice) => (
              <li key={invoice.number} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
                <span className="font-medium">{invoice.number}</span>
                <span className="ml-auto tabular-nums">{formatMoney(invoice.balance)}</span>
                <StatusPill status={invoice.status} />
              </li>
            ))}
          </ul>
          {first ? (
            <ButtonLink variant="primary" to={`/attention/${first}`} className="mt-4">
              Decide on {first}
            </ButtonLink>
          ) : null}
        </section>
      ) : null}
    </article>
  )
}
