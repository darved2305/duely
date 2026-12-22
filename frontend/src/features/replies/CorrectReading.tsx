import { useState } from 'react'
import { useCorrect } from '@/api/queries'
import type { ClaimKind, ReplyDetail } from '@/api/types'
import { RememberBox } from '@/components/RememberBox'
import { Button } from '@/components/ui/Button'
import { MoneyInput, Select, TextInput } from '@/components/ui/Field'
import { useBusinessNow } from '@/lib/clock'
import { formatLongDate, toDay } from '@/lib/dates'

type Meaning = ClaimKind | 'stop'

const meanings: { value: Meaning; label: string; lesson: string }[] = [
  { value: 'promise', label: 'A promise to pay', lesson: 'is a promise to pay' },
  { value: 'dispute', label: 'A dispute', lesson: 'is a dispute' },
  { value: 'paid', label: 'They say they paid', lesson: 'means they have already paid' },
  { value: 'stop', label: 'A request to stop emails', lesson: 'means they want no more emails' },
  { value: 'other', label: 'Nothing that matters', lesson: 'does not change anything' },
]

/** Long replies are about one invoice. Only short ones make a rule worth keeping. */
const SHORT_ENOUGH = 80

export function CorrectReading({ reply, onDone }: { reply: ReplyDetail; onDone: () => void }) {
  const now = useBusinessNow()
  const correct = useCorrect()
  const open = reply.invoices.filter((invoice) => invoice.status !== 'paid' && invoice.status !== 'closed')
  const [invoice, setInvoice] = useState(open[0]?.number ?? '')
  const current = reply.statements.find((statement) => statement.invoice_no === invoice)
  const [meaning, setMeaning] = useState<Meaning>(current?.kind === 'promise' ? 'dispute' : 'promise')
  const [dueOn, setDueOn] = useState('')
  const [amount, setAmount] = useState(0)
  const [remember, setRemember] = useState(true)

  if (open.length === 0) return <p className="text-ink-2">These invoices are finished, so there is nothing left to correct.</p>

  const chosen = meanings.find((item) => item.value === meaning)
  const lesson = reply.text.length <= SHORT_ENOUGH && chosen ? `“${reply.text}” ${chosen.lesson}` : undefined

  const save = () =>
    correct.mutate(
      {
        id: reply.id,
        invoice,
        kind: meaning === 'stop' ? 'other' : meaning,
        wants_to_stop: meaning === 'stop',
        due_on: meaning === 'promise' ? dueOn : undefined,
        amount: meaning === 'promise' && amount > 0 ? amount : undefined,
        lesson: remember ? lesson : undefined,
      },
      { onSuccess: onDone },
    )

  const field = 'flex flex-col gap-1.5'
  return (
    <div className="flex flex-col gap-4 rounded-xl border border-line p-4">
      <div className="flex flex-wrap items-end gap-3">
        {open.length > 1 ? (
          <label className={field}>
            <span className="text-sm text-ink-2">For</span>
            <Select className="w-32" value={invoice} onChange={(event) => setInvoice(event.target.value)}>
              {open.map((item) => (
                <option key={item.number}>{item.number}</option>
              ))}
            </Select>
          </label>
        ) : null}
        <label className={field}>
          <span className="text-sm text-ink-2">This reply is really</span>
          <Select className="w-56" value={meaning} onChange={(event) => setMeaning(event.target.value as Meaning)}>
            {meanings.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </Select>
        </label>
        {meaning === 'promise' ? (
          <>
            <label className={field}>
              <span className="text-sm text-ink-2">They will pay by</span>
              <TextInput type="date" min={now ? toDay(now) : undefined} value={dueOn} onChange={(event) => setDueOn(event.target.value)} />
            </label>
            <label className={field}>
              <span className="text-sm text-ink-2">Amount, if not all of it</span>
              <MoneyInput value={amount} onChange={setAmount} className="w-40" />
            </label>
          </>
        ) : null}
      </div>
      {lesson ? <RememberBox text={lesson} checked={remember} onChange={setRemember} /> : null}
      <div className="flex gap-2">
        <Button variant="primary" onClick={save} disabled={correct.isPending || !invoice || (meaning === 'promise' && !dueOn)}>
          {meaning === 'promise' && dueOn ? `Save as promised for ${formatLongDate(dueOn)}` : 'Save'}
        </Button>
        <Button variant="quiet" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </div>
  )
}
