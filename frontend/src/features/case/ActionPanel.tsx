import { useId, useState } from 'react'
import { type ActionRequest, useAct } from '@/api/queries'
import type { ActionName, Invoice, Statement } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { MoneyInput, TextInput } from '@/components/ui/Field'
import { useBusinessNow } from '@/lib/clock'
import { formatLongDate, toDay } from '@/lib/dates'
import { formatMoney } from '@/lib/format'
import { actionLabels } from '@/lib/statuses'

/** These need nothing more than a click. */
const immediate = new Set<ActionName>(['start', 'not_received', 'resume', 'stop'])

interface ActionPanelProps {
  invoice: Invoice
  statement?: Statement | null
  /** Something above is the likelier choice, so no button here stands out. */
  secondary?: boolean
}

/** Every action the rules allow for this invoice. The first is the one a person most likely wants. */
export function ActionPanel({ invoice, statement, secondary = false }: ActionPanelProps) {
  const act = useAct(invoice)
  const [open, setOpen] = useState<ActionName | null>(null)
  if (invoice.actions.length === 0) return null

  const send = (request: ActionRequest) => act.mutate(request)
  const choose = (action: ActionName) => (immediate.has(action) ? send({ action }) : setOpen(open === action ? null : action))

  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {invoice.actions.map((action, index) => (
          <Button
            key={action}
            variant={index === 0 && !secondary ? 'primary' : 'outline'}
            aria-expanded={immediate.has(action) ? undefined : open === action}
            disabled={act.isPending}
            onClick={() => choose(action)}
          >
            {action === 'resume' && invoice.status === 'opted_out' ? 'Email them anyway' : actionLabels[action]}
          </Button>
        ))}
      </div>
      {open && !immediate.has(open) ? (
        <ActionForm
          key={`${open}${invoice.version}`}
          action={open}
          invoice={invoice}
          statement={statement}
          busy={act.isPending}
          onCancel={() => setOpen(null)}
          onSend={(request) => {
            setOpen(null)
            send(request)
          }}
        />
      ) : null}
    </div>
  )
}

interface FormProps {
  action: ActionName
  invoice: Invoice
  statement?: Statement | null
  busy: boolean
  onCancel: () => void
  onSend: (request: ActionRequest) => void
}

function ActionForm({ action, invoice, statement, busy, onCancel, onSend }: FormProps) {
  const now = useBusinessNow()
  const [amount, setAmount] = useState(invoice.claimed_amount ?? invoice.balance)
  const [writeOff, setWriteOff] = useState(false)
  const [credit, setCredit] = useState(0)
  const [dueOn, setDueOn] = useState('')
  const [note, setNote] = useState('')
  const noteId = useId()

  const left = invoice.balance - amount
  const tooMuch = action === 'confirm_payment' ? left < 0 : credit > invoice.balance
  const ready = {
    confirm_payment: amount > 0 && !tooMuch,
    resolve_dispute: !tooMuch,
    record_promise: dueOn !== '',
    mark_disputed: true,
    close: note.trim() !== '',
    start: true,
    not_received: true,
    resume: true,
    stop: true,
  }[action]

  const request: ActionRequest = {
    action,
    note: note.trim(),
    ...(action === 'confirm_payment' ? { amount, credit: writeOff ? left : 0 } : {}),
    ...(action === 'resolve_dispute' ? { credit } : {}),
    ...(action === 'record_promise' ? { due_on: dueOn } : {}),
  }

  return (
    <form
      className="mt-3 flex flex-col gap-3 rounded-xl border border-line bg-raised/50 p-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (ready) onSend(request)
      }}
    >
      {action === 'confirm_payment' ? (
        <>
          <label className="flex flex-wrap items-center justify-between gap-2">
            Amount received
            <MoneyInput autoFocus value={amount} onChange={setAmount} className="w-44" />
          </label>
          {left > 0 && amount > 0 ? (
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-2">The other {formatMoney(left)}</legend>
              {[
                { value: false, text: invoice.promise.length ? 'Is still owed, and promised' : 'Is still owed' },
                { value: true, text: 'Will not be collected, for example TDS' },
              ].map((option) => (
                <label key={option.text} className="flex items-center gap-2.5">
                  <input type="radio" name="rest" checked={writeOff === option.value} onChange={() => setWriteOff(option.value)} className="size-4 accent-blue" />
                  {option.text}
                </label>
              ))}
            </fieldset>
          ) : null}
        </>
      ) : null}
      {action === 'resolve_dispute' ? (
        <label className="flex flex-wrap items-center justify-between gap-2">
          <span>
            Credit to the customer
            <span className="block text-sm text-ink-2">{formatMoney(Math.max(invoice.balance - credit, 0))} will still be owed, and chasing starts again</span>
          </span>
          <MoneyInput autoFocus value={credit} onChange={setCredit} className="w-44" />
        </label>
      ) : null}
      {action === 'record_promise' ? (
        <label className="flex flex-wrap items-center justify-between gap-2">
          They will pay by
          <TextInput autoFocus type="date" required min={now ? toDay(now) : undefined} value={dueOn} onChange={(event) => setDueOn(event.target.value)} className="w-44" />
        </label>
      ) : null}
      {tooMuch ? <p className="text-sm text-red-ink">Only {formatMoney(invoice.balance)} is still owed</p> : null}
      <div className="flex flex-col gap-1.5">
        <label htmlFor={noteId} className="text-sm text-ink-2">
          {action === 'close' ? 'Why is it being closed?' : 'Note, if it helps'}
        </label>
        <TextInput
          id={noteId}
          autoFocus={action === 'close' || action === 'mark_disputed'}
          value={note}
          maxLength={500}
          placeholder={action === 'confirm_payment' ? (statement?.payment_reference ?? undefined) : undefined}
          onChange={(event) => setNote(event.target.value)}
        />
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" disabled={!ready || busy}>
          {action === 'record_promise' && dueOn ? `Record ${formatLongDate(dueOn)}` : actionLabels[action]}
        </Button>
      </div>
    </form>
  )
}
