import { Paperclip } from '@phosphor-icons/react'
import type { Reply, Statement } from '@/api/types'
import { formatDate, formatTime } from '@/lib/dates'

/** Marks the words the agent relied on, inside everything the customer wrote. */
function Marked({ text, quote }: { text: string; quote: string | undefined }) {
  const at = quote ? text.toLowerCase().indexOf(quote.toLowerCase()) : -1
  if (!quote || at < 0 || quote.length >= text.trim().length - 1) return text
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded-sm bg-orange/20 px-0.5 text-ink">{text.slice(at, at + quote.length)}</mark>
      {text.slice(at + quote.length)}
    </>
  )
}

export function ReplyCard({ reply, statement }: { reply: Reply; statement?: Statement | null }) {
  return (
    <figure className="rounded-xl border border-line">
      <blockquote className="px-5 py-4 text-lg text-pretty whitespace-pre-wrap">
        {reply.text ? <Marked text={reply.text} quote={statement?.quote} /> : <span className="text-ink-2">The email has no text.</span>}
      </blockquote>
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-5 py-2.5 text-sm text-ink-2">
        <span className="truncate">{reply.from}</span>
        {reply.attachments.map((name) => (
          <span key={name} className="flex items-center gap-1">
            <Paperclip weight="bold" className="size-3.5" />
            {name}
          </span>
        ))}
        <time className="ml-auto whitespace-nowrap tabular-nums">
          {formatDate(reply.at)}, {formatTime(reply.at)}
        </time>
      </figcaption>
    </figure>
  )
}
