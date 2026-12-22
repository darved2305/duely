import { X } from '@phosphor-icons/react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useInvoices, usePlaybook, useStartChasing } from '@/api/queries'
import type { Step, TrackedInvoice } from '@/api/types'
import { type StartScope, useUi } from '@/app/ui'
import { Button, IconButton } from '@/components/ui/Button'
import { Checkbox, Select } from '@/components/ui/Field'
import { Overlay } from '@/components/ui/Overlay'
import { Segmented } from '@/components/ui/Segmented'
import { useBusinessNow } from '@/lib/clock'
import { cx } from '@/lib/cx'
import { DAY_MS, daysBetween, formatDate, formatWeekday, toDay } from '@/lib/dates'
import { formatMoney, plural } from '@/lib/format'
import { eligibilityOf, fillTemplate, groups, invoicesIn } from './scope'

const scopeTypes = [
  { value: 'invoice', label: 'Invoice' },
  { value: 'customer', label: 'Customer' },
  { value: 'group', label: 'Group' },
] as const

export function StartPanel() {
  const scope = useUi((state) => state.startScope)
  const close = useUi((state) => state.closeStart)
  return (
    <Overlay open={scope !== null} onClose={close} label="Start follow-ups" shape="panel">
      {scope ? <StartForm initialScope={scope} onClose={close} /> : null}
    </Overlay>
  )
}

function StartForm({ initialScope, onClose }: { initialScope: StartScope; onClose: () => void }) {
  const invoices = useInvoices().data ?? []
  const now = useBusinessNow() ?? Date.now()
  const start = useStartChasing()
  const [scope, setScope] = useState(initialScope)
  const [wait, setWait] = useState<'0' | '1' | '7'>('0')
  /** Invoices where the person went against the suggestion. */
  const [flipped, setFlipped] = useState<ReadonlySet<string>>(new Set())

  const shown = invoicesIn(scope, invoices, now)
  const isIn = (invoice: TrackedInvoice) => {
    const { status } = eligibilityOf(invoice)
    return status !== 'blocked' && (status === 'ready') !== flipped.has(invoice.number)
  }
  const included = shown.filter(isIn)
  const [example] = included
  const suggested = shown.filter((invoice) => eligibilityOf(invoice).status === 'ready')
  const leftOut = shown.filter((invoice) => eligibilityOf(invoice).status !== 'ready')
  const startsAt = now + Number(wait) * DAY_MS

  const toggle = (number: string) =>
    setFlipped((current) => {
      const next = new Set(current)
      if (!next.delete(number)) next.add(number)
      return next
    })

  const changeScope = (next: StartScope) => {
    setScope(next)
    setFlipped(new Set())
  }

  const go = () =>
    start.mutate({ invoices: included.map((invoice) => invoice.number), on: wait === '0' ? undefined : toDay(startsAt) }, { onSuccess: onClose })

  const list = (items: TrackedInvoice[]) => (
    <ul className="divide-y divide-line rounded-xl border border-line">
      {items.map((invoice) => (
        <Pick key={invoice.number} invoice={invoice} now={now} checked={isIn(invoice)} onToggle={() => toggle(invoice.number)} />
      ))}
    </ul>
  )

  return (
    <>
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-line pr-3 pl-5">
        <h2 className="text-lg font-semibold">Start follow-ups</h2>
        <IconButton label="Close" onClick={onClose}>
          <X weight="bold" className="size-4" />
        </IconButton>
      </header>
      <div className="flex min-h-0 flex-1 flex-col gap-7 overflow-y-auto p-5">
        <ScopePicker scope={scope} onChange={changeScope} invoices={invoices} />
        {suggested.length > 0 ? (
          <section className="flex flex-col gap-2">
            <h3 className="font-semibold">Will get emails</h3>
            {list(suggested)}
          </section>
        ) : null}
        {leftOut.length > 0 ? (
          <section className="flex flex-col gap-2">
            <h3 className="font-semibold">Left out</h3>
            {leftOut.some((invoice) => eligibilityOf(invoice).status === 'skipped') ? <p className="text-ink-2">Tick any you want to include anyway.</p> : null}
            {list(leftOut)}
          </section>
        ) : null}
        {shown.length === 0 ? <p className="text-ink-2">No invoice is in this group right now.</p> : null}
        {example ? (
          <>
            <section className="flex flex-col gap-2">
              <h3 className="font-semibold">First email</h3>
              <div className="flex flex-wrap items-center gap-3">
                <Segmented
                  label="First email"
                  options={[
                    { value: '0', label: 'Now' },
                    { value: '1', label: 'Tomorrow' },
                    { value: '7', label: 'In a week' },
                  ]}
                  value={wait}
                  onChange={setWait}
                />
                <span className="text-ink-2">{formatWeekday(startsAt)}</span>
              </div>
            </section>
            <Preview key={example.number} example={example} startsAt={startsAt} onClose={onClose} />
          </>
        ) : null}
      </div>
      <footer className="flex shrink-0 items-center justify-between gap-3 border-t border-line px-5 py-3">
        <p className="text-ink-2 tabular-nums">{formatMoney(included.reduce((sum, invoice) => sum + invoice.balance, 0))}</p>
        <Button variant="primary" className="h-9 px-4" disabled={included.length === 0 || start.isPending} onClick={go}>
          {included.length === 0 ? 'Nothing selected' : `Start for ${plural(included.length, 'invoice')}`}
        </Button>
      </footer>
    </>
  )
}

function ScopePicker({ scope, onChange, invoices }: { scope: StartScope; onChange: (scope: StartScope) => void; invoices: TrackedInvoice[] }) {
  const open = invoices.filter((invoice) => invoice.balance > 0)
  const customers = [...new Map(open.map((invoice) => [invoice.customer_slug, invoice.customer]))]
  const changeType = (type: StartScope['type']) => {
    if (type === 'invoice') onChange({ type, numbers: open.slice(0, 1).map((invoice) => invoice.number) })
    if (type === 'customer') onChange({ type, slug: customers[0]?.[0] ?? '' })
    if (type === 'group') onChange({ type, id: 'ready' })
  }
  const select = 'min-w-52 flex-1'
  return (
    <div className="flex flex-wrap gap-3">
      <Segmented label="Start follow-ups for" options={scopeTypes} value={scope.type} onChange={changeType} />
      {scope.type === 'invoice' && scope.numbers.length <= 1 ? (
        <Select className={select} aria-label="Invoice" value={scope.numbers[0]} onChange={(event) => onChange({ type: 'invoice', numbers: [event.target.value] })}>
          {open.map((invoice) => (
            <option key={invoice.number} value={invoice.number}>
              {invoice.number}, {invoice.customer}
            </option>
          ))}
        </Select>
      ) : null}
      {scope.type === 'customer' ? (
        <Select className={select} aria-label="Customer" value={scope.slug} onChange={(event) => onChange({ type: 'customer', slug: event.target.value })}>
          {customers.map(([slug, name]) => (
            <option key={slug} value={slug}>
              {name}
            </option>
          ))}
        </Select>
      ) : null}
      {scope.type === 'group' ? (
        <Select className={select} aria-label="Group" value={scope.id} onChange={(event) => onChange({ type: 'group', id: event.target.value })}>
          {groups.map((group) => (
            <option key={group.id} value={group.id}>
              {group.label}
            </option>
          ))}
        </Select>
      ) : null}
    </div>
  )
}

function Pick({ invoice, now, checked, onToggle }: { invoice: TrackedInvoice; now: number; checked: boolean; onToggle: () => void }) {
  const eligibility = eligibilityOf(invoice)
  const blocked = eligibility.status === 'blocked'
  return (
    <li>
      <label className={cx('flex items-center gap-3 px-3.5 py-2.5', blocked ? 'cursor-not-allowed' : 'cursor-pointer')}>
        <Checkbox checked={checked} disabled={blocked} onChange={onToggle} />
        <span className="min-w-0 flex-1">
          <span className={cx('block truncate', checked ? 'font-medium' : 'text-ink-2')}>{invoice.customer}</span>
          <span className="block text-sm text-ink-2">
            {invoice.number}
            {eligibility.status === 'ready' ? `, ${plural(daysBetween(invoice.due_on, now), 'day')} overdue` : `. ${eligibility.reason}`}
          </span>
        </span>
        <span className="tabular-nums">{formatMoney(invoice.balance)}</span>
      </label>
    </li>
  )
}

function Preview({ example, startsAt, onClose }: { example: TrackedInvoice; startsAt: number; onClose: () => void }) {
  const steps: Step[] = usePlaybook(example.customer_slug)?.steps ?? []
  const [chosen, setChosen] = useState(1)
  const step = steps.find((item) => item.number === chosen) ?? steps[0]
  if (!step) return null
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-semibold">What {example.customer} will get</h3>
        <Link to="/follow-ups?view=steps" onClick={onClose} className="shrink-0 text-sm text-ink-2 underline underline-offset-3 hover:text-ink">
          Change the steps
        </Link>
      </div>
      <div className="overflow-hidden rounded-xl border border-line">
        <div role="tablist" aria-label="Emails" className="flex overflow-x-auto border-b border-line">
          {steps.map((item) => (
            <button
              key={item.number}
              type="button"
              role="tab"
              aria-selected={item === step}
              onClick={() => setChosen(item.number)}
              className={cx(
                'min-w-24 flex-1 border-line px-3 py-2 text-left transition-colors not-first:border-l focus-visible:-outline-offset-2',
                item === step ? 'bg-raised' : 'text-ink-2 hover:text-ink',
              )}
            >
              <span className="block truncate font-medium">{item.name}</span>
              <span className="block text-sm text-ink-2">{formatDate(startsAt + item.day * DAY_MS)}</span>
            </button>
          ))}
        </div>
        <div className="p-4">
          <p className="mb-2 text-sm break-words text-ink-2">To {example.email}</p>
          <p className="mb-2 font-medium">{fillTemplate(step.subject, example)}</p>
          <p className="whitespace-pre-line text-ink-2">{fillTemplate(step.body, example)}</p>
        </div>
      </div>
      <p className="text-sm text-ink-2">Emails stop as soon as they promise, dispute or say they paid.</p>
    </section>
  )
}
