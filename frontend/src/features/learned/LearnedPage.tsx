import { Check, PencilSimple, Trash } from '@phosphor-icons/react'
import { AnimatePresence, motion } from 'motion/react'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'
import { useChangeLesson, useForget, useInvoices, useLessons, useTeach } from '@/api/queries'
import type { Lesson } from '@/api/types'
import { pages } from '@/app/pages'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button, IconButton } from '@/components/ui/Button'
import { Empty } from '@/components/ui/Empty'
import { Select, TextInput } from '@/components/ui/Field'
import { Segmented } from '@/components/ui/Segmented'
import { plural } from '@/lib/format'

const topics = [
  { value: 'reading', label: 'Reading replies' },
  { value: 'name', label: 'Names on the bank statement' },
] as const

type Topic = (typeof topics)[number]['value']

export function LearnedPage() {
  const { data: lessons, error } = useLessons()
  if (error) return <Empty title="This could not be loaded">{error.message}</Empty>
  if (!lessons) return null
  return (
    <>
      <PageHeader title="What it has learned" icon={pages.learned.icon} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-3xl flex-col gap-9 p-6 pb-12">
          <TeachForm />
          {topics.map((topic) => {
            const items = lessons.filter((lesson) => lesson.kind === topic.value)
            return (
              <section key={topic.value}>
                <h2 className="mb-1 text-lg font-semibold">{topic.label}</h2>
                {items.length === 0 ? (
                  <p className="text-ink-2">Nothing here yet.</p>
                ) : (
                  <ul className="divide-y divide-line border-y border-line">
                    <AnimatePresence initial={false} mode="popLayout">
                      {items.map((lesson) => (
                        <LessonRow key={lesson.id} lesson={lesson} />
                      ))}
                    </AnimatePresence>
                  </ul>
                )}
              </section>
            )
          })}
        </div>
      </div>
    </>
  )
}

function TeachForm() {
  const teach = useTeach()
  const invoices = useInvoices().data ?? []
  const customers = [...new Map(invoices.map((invoice) => [invoice.customer_slug, invoice.customer]))].toSorted((a, b) => a[1].localeCompare(b[1]))
  const [topic, setTopic] = useState<Topic>('reading')
  const [customer, setCustomer] = useState('')
  const [text, setText] = useState('')
  const ready = text.trim().length > 2 && (topic === 'reading' || customer !== '')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!ready) return
    const said = text.trim()
    teach.mutate(topic === 'reading' ? { kind: topic, text: said, customer: customer || undefined } : { kind: topic, alias: said, customer }, { onSuccess: () => setText('') })
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3 rounded-xl border border-line p-4">
      <Segmented label="What it is about" options={topics} value={topic} onChange={setTopic} />
      <div className="flex flex-wrap gap-2">
        <TextInput
          aria-label={topic === 'reading' ? 'Something the agent should know' : 'The name as the bank shows it'}
          placeholder={topic === 'reading' ? 'For example: “process soon” means within 3 days' : 'For example: CCC LOGISTICS'}
          className="min-w-64 flex-1"
          maxLength={topic === 'reading' ? 200 : 80}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Select className="w-56" aria-label="Which customer" value={customer} onChange={(event) => setCustomer(event.target.value)}>
          <option value="">{topic === 'reading' ? 'Every customer' : 'Choose a customer'}</option>
          {customers.map(([slug, name]) => (
            <option key={slug} value={slug}>
              {name}
            </option>
          ))}
        </Select>
        <Button type="submit" variant="primary" className="h-9" disabled={!ready || teach.isPending}>
          Teach
        </Button>
      </div>
    </form>
  )
}

function LessonRow({ lesson }: { lesson: Lesson }) {
  const change = useChangeLesson()
  const forget = useForget()
  const [draft, setDraft] = useState<string | null>(null)

  const save = (event: FormEvent) => {
    event.preventDefault()
    if (draft?.trim()) change.mutate({ id: lesson.id, text: draft.trim() })
    setDraft(null)
  }

  return (
    <motion.li layout="position" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }} className="flex flex-wrap items-center gap-x-4 gap-y-3 py-4">
      <div className="min-w-64 flex-1">
        {draft === null ? (
          <p className="font-medium text-pretty">{lesson.text}</p>
        ) : (
          <form onSubmit={save} className="flex gap-2">
            <TextInput
              autoFocus
              aria-label="What the agent should remember"
              className="min-w-0 flex-1"
              maxLength={200}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => event.key === 'Escape' && setDraft(null)}
            />
            <Button type="submit" variant="primary" className="h-9">
              <Check weight="bold" className="size-4" />
              Save
            </Button>
          </form>
        )}
        <p className="mt-1 flex flex-wrap gap-x-3 text-sm text-ink-2">
          {lesson.customer_slug ? (
            <Link to={`/customers/${lesson.customer_slug}`} className="underline underline-offset-3 hover:text-ink">
              {lesson.customer}
            </Link>
          ) : (
            <span>Every customer</span>
          )}
          <span>{lesson.source}</span>
          <span>{lesson.times_used ? `Used ${plural(lesson.times_used, 'time')}` : 'Not used yet'}</span>
        </p>
      </div>
      <div className="flex">
        {lesson.kind === 'reading' ? (
          <IconButton label="Edit" onClick={() => setDraft(lesson.text)}>
            <PencilSimple weight="fill" className="size-4" />
          </IconButton>
        ) : null}
        <IconButton label="Forget" disabled={forget.isPending} onClick={() => forget.mutate(lesson.id)}>
          <Trash weight="fill" className="size-4" />
        </IconButton>
      </div>
    </motion.li>
  )
}
