import { useState } from 'react'
import { useAssignReply, useDismissReply, useInvoices } from '@/api/queries'
import type { Reply } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Field'
import { ReplyCard } from '@/features/case/ReplyCard'

const numberIn = (text: string) => {
  const digits = /\bINV[\s-]*(\d{2,6})\b/i.exec(text)?.[1]
  return digits ? `INV-${digits}` : ''
}

/** An email nobody could be matched to. A person says what it is about, and the agent takes it from there. */
export function StrayReply({ reply }: { reply: Reply }) {
  const open = (useInvoices().data ?? []).filter((invoice) => invoice.status !== 'paid' && invoice.status !== 'closed')
  const assign = useAssignReply()
  const dismiss = useDismissReply()
  const named = numberIn(`${reply.subject} ${reply.text}`)
  const [chosen, setChosen] = useState('')
  const invoice = chosen || (open.some((item) => item.number === named) ? named : '')

  return (
    <article className="mx-auto flex max-w-3xl flex-col gap-6 p-6">
      <header>
        <h2 className="text-xl font-semibold tracking-tight">{reply.subject || 'No subject'}</h2>
        <p className="text-pretty text-ink-2">
          This address is not one of our customers and the email does not answer one of ours, so the agent has not acted on it.
        </p>
      </header>
      <ReplyCard reply={reply} />
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="The invoice this email is about" value={invoice} onChange={(event) => setChosen(event.target.value)} className="w-72 max-w-full">
          <option value="">Which invoice is it about?</option>
          {open.map((item) => (
            <option key={item.number} value={item.number}>
              {item.number}, {item.customer}
            </option>
          ))}
        </Select>
        <Button variant="primary" className="h-9" disabled={!invoice || assign.isPending} onClick={() => assign.mutate({ id: reply.id, invoice })}>
          Let the agent read it
        </Button>
        <Button className="h-9" disabled={dismiss.isPending} onClick={() => dismiss.mutate(reply.id)}>
          Not about an invoice
        </Button>
      </div>
    </article>
  )
}
