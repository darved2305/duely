import { PaperPlaneRight } from '@phosphor-icons/react'
import { motion } from 'motion/react'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { useUi } from '@/app/ui'
import { Button } from '@/components/ui/Button'
import { Mark } from '@/components/ui/Mark'
import { AnswerView } from './AnswerView'

const suggested = [
  'What should I focus on today?',
  'How much will we collect this month?',
  'Who owes the most?',
  'Which payments are due next week?',
  'Which disputes are open?',
  'Has anyone broken a promise?',
  'What changed since yesterday?',
  'Where does Trident Hardware Mart stand?',
]

export function AskPage() {
  const { questions, ask, clearQuestions } = useUi()
  const latest = useRef<HTMLLIElement>(null)

  useEffect(() => {
    latest.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [questions.length])

  if (questions.length === 0) {
    return (
      <div className="flex min-h-0 flex-1 overflow-y-auto">
        <div className="m-auto flex w-full max-w-2xl flex-col gap-6 p-6">
          <div className="flex items-center gap-3.5">
            <Mark className="size-10" />
            <h1 className="text-2xl font-semibold tracking-tight">What do you want to know, Meera?</h1>
          </div>
          <Composer onAsk={ask} />
          <Suggestions asked={[]} onAsk={ask} />
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <h1 className="sr-only">Ask the agent</h1>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <ol className="mx-auto flex max-w-2xl flex-col gap-10 p-6">
          {questions.map((question, index) => (
            <li key={question.id} ref={index === questions.length - 1 ? latest : undefined} className="flex scroll-mt-6 flex-col gap-5">
              <motion.p
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.18 }}
                className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-raised px-4 py-2.5"
              >
                {question.text}
              </motion.p>
              <AnswerView question={question} />
            </li>
          ))}
        </ol>
      </div>
      <div className="shrink-0 border-t border-line">
        <div className="mx-auto flex max-w-2xl flex-col gap-3 px-6 py-4">
          <div className="flex items-start gap-3">
            <div className="flex-1 overflow-x-auto mask-r-from-90% [scrollbar-width:none] [&>div]:flex-nowrap">
              <Suggestions asked={questions.map((question) => question.text)} onAsk={ask} />
            </div>
            <Button variant="quiet" onClick={clearQuestions}>
              Clear
            </Button>
          </div>
          <Composer onAsk={ask} />
        </div>
      </div>
    </div>
  )
}

function Composer({ onAsk }: { onAsk: (question: string) => void }) {
  const [text, setText] = useState('')
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!text.trim()) return
    onAsk(text.trim())
    setText('')
  }
  return (
    <form onSubmit={submit} className="flex items-center gap-2 rounded-xl border border-line-strong bg-raised p-2 pl-4 transition-colors focus-within:border-ink-3">
      <input
        autoFocus
        aria-label="Ask the agent"
        placeholder="Ask about a customer, an invoice or this month"
        maxLength={300}
        value={text}
        onChange={(event) => setText(event.target.value)}
        className="h-9 min-w-0 flex-1 bg-transparent text-lg outline-none"
      />
      <Button type="submit" variant="primary" aria-label="Ask" disabled={!text.trim()} className="size-9 px-0!">
        <PaperPlaneRight weight="fill" className="size-4" />
      </Button>
    </form>
  )
}

function Suggestions({ asked, onAsk }: { asked: string[]; onAsk: (question: string) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {suggested
        .filter((question) => !asked.includes(question))
        .map((question) => (
          <Button key={question} onClick={() => onAsk(question)} className="font-normal">
            {question}
          </Button>
        ))}
    </div>
  )
}
