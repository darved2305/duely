import { Minus, Plus, Trash } from '@phosphor-icons/react'
import { useState } from 'react'
import { useInvoices, usePlaybooks, useResetSteps, useRunning, useSaveSteps } from '@/api/queries'
import type { Invoice, Playbooks, Step } from '@/api/types'
import { Button, IconButton } from '@/components/ui/Button'
import { Select, TextArea, TextInput } from '@/components/ui/Field'
import { Segmented } from '@/components/ui/Segmented'
import { cx } from '@/lib/cx'
import { plural } from '@/lib/format'
import { bodyIn, fillTemplate, type Voice } from './scope'

const voices: readonly { value: Voice; label: string }[] = [
  { value: 'softer', label: 'Softer' },
  { value: 'standard', label: 'Standard' },
  { value: 'firmer', label: 'Firmer' },
]

const EVERYONE = 'everyone'
const MOST_STEPS = 10

export function StepsEditor() {
  const [owner, setOwner] = useState(EVERYONE)
  const playbooks = usePlaybooks().data
  const invoices = useInvoices().data
  if (!playbooks || !invoices) return null
  const customers = [...new Map(invoices.map((invoice) => [invoice.customer_slug, invoice.customer]))].toSorted((a, b) => a[1].localeCompare(b[1]))
  const saved = (owner === EVERYONE ? undefined : playbooks.customers[owner]) ?? playbooks.everyone

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex max-w-5xl flex-col gap-6 p-6 pb-0">
        <label className="flex flex-wrap items-center gap-3">
          <span>These steps are for</span>
          <Select className="w-64" value={owner} onChange={(event) => setOwner(event.target.value)}>
            <option value={EVERYONE}>Everyone</option>
            {customers.map(([slug, name]) => (
              <option key={slug} value={slug}>
                {name}
                {slug in playbooks.customers ? ' (own steps)' : ''}
              </option>
            ))}
          </Select>
        </label>
        <StepsForm
          key={owner + JSON.stringify(saved)}
          owner={owner}
          name={customers.find(([slug]) => slug === owner)?.[1] ?? 'everyone'}
          saved={saved}
          playbooks={playbooks}
          example={invoices.find((invoice) => owner === EVERYONE || invoice.customer_slug === owner)}
        />
      </div>
    </div>
  )
}

interface StepsFormProps {
  owner: string
  name: string
  saved: Step[]
  playbooks: Playbooks
  example?: Invoice
}

function StepsForm({ owner, name, saved, playbooks, example }: StepsFormProps) {
  const running = useRunning(owner).data ?? 0
  const save = useSaveSteps()
  const reset = useResetSteps()
  const [steps, setSteps] = useState(saved)
  const [selected, setSelected] = useState(saved[0]?.number ?? 1)

  const index = Math.max(0, steps.findIndex((step) => step.number === selected))
  const step = steps[index]
  const changed = JSON.stringify(steps) !== JSON.stringify(saved)
  const complete = steps.every((item) => item.name.trim() && item.subject.trim() && item.body.trim())
  const voice = step ? voices.find(({ value }) => bodyIn(value, step, playbooks.supplied) === step.body)?.value : undefined
  const hasOwn = owner === EVERYONE ? JSON.stringify(playbooks.everyone) !== JSON.stringify(playbooks.supplied) : owner in playbooks.customers

  const update = (change: Partial<Step>) => setSteps(steps.map((item, at) => (at === index ? { ...item, ...change } : item)))

  /** Move one email. Later emails move with it, so the gaps between them stay. */
  const shift = (at: number, days: number) => setSteps(steps.map((item, position) => (position >= at ? { ...item, day: item.day + days } : item)))

  const addStep = () => {
    const number = Math.max(...steps.map((item) => item.number)) + 1
    setSteps([
      ...steps,
      {
        number,
        name: 'New email',
        day: (steps.at(-1)?.day ?? 0) + 3,
        subject: 'About {invoice_no}',
        body: 'Dear {contact_name},\n\nInvoice {invoice_no} for Rs {amount_inr} is still open. Could you please let us know when you will pay?\n\nRegards,\nAccounts Receivable',
      },
    ])
    setSelected(number)
  }

  /** The first email always goes out on the start day. */
  const removeStep = () => {
    const rest = steps.filter((item) => item !== step)
    const offset = rest[0]?.day ?? 0
    setSteps(rest.map((item) => ({ ...item, day: item.day - offset })))
  }

  return (
    <>
      <div className="grid gap-8 lg:grid-cols-[300px_1fr]">
        <section aria-label="Steps">
          <ol>
            {steps.map((item, at) => {
              const gap = item.day - (steps[at - 1]?.day ?? 0)
              return (
                <li key={item.number}>
                  {at > 0 ? (
                    <div className="ml-5 flex items-center gap-1 border-l border-line-strong py-2 pl-4 text-sm text-ink-2">
                      <IconButton label={`Wait one day less before ${item.name}`} disabled={gap <= 1} className="size-7 disabled:opacity-40" onClick={() => shift(at, -1)}>
                        <Minus weight="bold" className="size-3" />
                      </IconButton>
                      <span className="w-20 text-center tabular-nums">Wait {plural(gap, 'day')}</span>
                      <IconButton label={`Wait one day more before ${item.name}`} className="size-7" onClick={() => shift(at, 1)}>
                        <Plus weight="bold" className="size-3" />
                      </IconButton>
                    </div>
                  ) : null}
                  <button
                    type="button"
                    aria-pressed={at === index}
                    onClick={() => setSelected(item.number)}
                    className={cx(
                      'flex w-full items-baseline justify-between gap-3 rounded-xl border px-4 py-3 text-left transition-colors',
                      at === index ? 'border-ink bg-raised' : 'border-line-strong hover:bg-raised/60',
                    )}
                  >
                    <span className="truncate font-medium">{item.name || 'No name'}</span>
                    <span className="shrink-0 text-sm text-ink-2 tabular-nums">{item.day === 0 ? 'Start day' : `Day ${item.day}`}</span>
                  </button>
                </li>
              )
            })}
          </ol>
          {steps.length < MOST_STEPS ? (
            <div className="ml-5 border-l border-dashed border-line-strong py-2 pl-4">
              <Button variant="quiet" className="-ml-2" onClick={addStep}>
                <Plus weight="bold" className="size-3.5" />
                Add an email
              </Button>
            </div>
          ) : null}
          <p className="mt-2 text-sm text-pretty text-ink-2">
            {plural(playbooks.reply_window, 'day')} after the last email, the agent brings the invoice to you. It stops early if they promise, dispute or say they paid.
          </p>
        </section>

        {step ? (
          <section aria-label={step.name} className="flex min-w-0 flex-col gap-5">
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex min-w-48 flex-1 flex-col gap-1.5">
                <span className="text-sm text-ink-2">Name</span>
                <TextInput value={step.name} maxLength={60} onChange={(event) => update({ name: event.target.value })} />
              </label>
              {bodyIn('softer', step, playbooks.supplied) ? (
                <Segmented label="Tone" options={voices} value={voice ?? ('' as Voice)} onChange={(value) => update({ body: bodyIn(value, step, playbooks.supplied) ?? step.body })} />
              ) : null}
              <IconButton label={`Remove ${step.name}`} disabled={steps.length === 1} className="disabled:opacity-40" onClick={removeStep}>
                <Trash weight="fill" className="size-4" />
              </IconButton>
            </div>
            <label className="flex flex-col gap-1.5">
              <span className="text-sm text-ink-2">Subject</span>
              <TextInput value={step.subject} maxLength={200} onChange={(event) => update({ subject: event.target.value })} />
            </label>
            <label className="flex flex-col gap-1.5">
              <span className="text-sm text-ink-2">Email. Words in {'{brackets}'} are filled in for each invoice.</span>
              <TextArea value={step.body} maxLength={4000} onChange={(event) => update({ body: event.target.value })} />
            </label>
            {example ? (
              <div className="rounded-xl bg-raised p-4">
                <p className="mb-2 text-sm text-ink-2">How {example.customer} would see it</p>
                <p className="mb-2 font-medium">{fillTemplate(step.subject, example)}</p>
                <p className="whitespace-pre-line text-ink-2">{fillTemplate(step.body, example)}</p>
              </div>
            ) : null}
          </section>
        ) : null}
      </div>
      <div className="sticky bottom-0 -mx-6 flex flex-wrap items-center gap-2 border-t border-line bg-surface px-6 py-3">
        <p className="mr-auto text-ink-2">
          {!changed ? 'No unsaved changes.' : running > 0 ? `This changes the emails still to go out on ${plural(running, 'invoice')}.` : 'This applies to follow-ups you start from now on.'}
        </p>
        {hasOwn ? (
          <Button variant="quiet" disabled={reset.isPending} onClick={() => reset.mutate(owner)}>
            Use the standard steps
          </Button>
        ) : null}
        <Button variant="quiet" disabled={!changed} onClick={() => setSteps(saved)}>
          Discard
        </Button>
        <Button variant="primary" disabled={!changed || !complete || save.isPending} onClick={() => save.mutate({ owner, steps })}>
          Save for {name}
        </Button>
      </div>
    </>
  )
}
