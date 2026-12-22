import { PaperPlaneRight } from '@phosphor-icons/react'
import { type FormEvent, useState } from 'react'
import { useAgent, usePlayCustomer } from '@/api/queries'
import type { InvoiceDetail } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { TextArea } from '@/components/ui/Field'

const examples = ['Will pay by 8 January', 'Two boxes were damaged, please send a credit note', 'Payment kal tak ho jayega', 'Already paid, please check', 'Ok']

/** Answer as the customer. It goes out as a real email, and the agent finds it in its inbox. */
export function PlayCustomer({ invoice }: { invoice: InvoiceDetail }) {
  const allowed = useAgent().data?.can_play_customer
  const send = usePlayCustomer(invoice.number)
  const [text, setText] = useState('')
  const finished = invoice.status === 'paid' || invoice.status === 'closed'
  if (!allowed || finished || !invoice.emails_sent.some((email) => email.status === 'sent')) return null

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (text.trim()) send.mutate(text.trim(), { onSuccess: () => setText('') })
  }

  return (
    <section>
      <h3 className="mb-3 font-semibold">Reply as {invoice.contact_name}</h3>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <TextArea aria-label={`Reply as ${invoice.contact_name}`} rows={2} maxLength={1500} placeholder="Write what the customer would write, in any language" value={text} onChange={(event) => setText(event.target.value)} />
        <div className="flex flex-wrap items-center gap-2">
          {examples.map((example) => (
            <button key={example} type="button" onClick={() => setText(example)} className="rounded-full border border-line-strong px-3 py-1 text-sm text-ink-2 transition-colors hover:bg-raised hover:text-ink">
              {example}
            </button>
          ))}
          <Button type="submit" variant="primary" className="ml-auto" disabled={!text.trim() || send.isPending}>
            <PaperPlaneRight weight="fill" className="size-4" />
            Send
          </Button>
        </div>
      </form>
    </section>
  )
}
