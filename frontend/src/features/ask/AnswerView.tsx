import { ArrowRight } from '@phosphor-icons/react'
import { useQuery } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { Link } from 'react-router'
import { askAgent } from '@/api/queries'
import { StatusPill } from '@/components/StatusPill'
import { Button, ButtonLink } from '@/components/ui/Button'
import { Mark } from '@/components/ui/Mark'
import { formatMoney } from '@/lib/format'

const reveal = { hidden: { opacity: 0, y: 6 }, shown: { opacity: 1, y: 0, transition: { duration: 0.2 } } }

export function AnswerView({ question }: { question: { id: number; text: string } }) {
  /* An answer belongs to the moment it was given, so it is kept as it was and not refreshed. */
  const { data, error, refetch, isFetching } = useQuery({
    queryKey: ['answer', question.id],
    queryFn: () => askAgent(question.text),
    gcTime: Infinity,
    retry: false,
  })

  if (error && !isFetching) {
    return (
      <div className="flex items-start gap-3.5">
        <Mark className="mt-0.5 size-7" />
        <div className="flex flex-col items-start gap-3">
          <p className="text-lg">{error.message}</p>
          <Button onClick={() => void refetch()}>Try again</Button>
        </div>
      </div>
    )
  }
  if (!data) {
    return (
      <div role="status" className="flex items-center gap-3.5 text-ink-2">
        <Mark className="size-7 animate-pulse" />
        Looking it up
      </div>
    )
  }

  const { text, rows, note, link } = data
  return (
    <motion.div className="flex gap-3.5" initial="hidden" animate="shown" variants={{ shown: { transition: { staggerChildren: 0.04 } } }}>
      <Mark className="mt-0.5 size-7" />
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <motion.p variants={reveal} className="text-lg leading-relaxed text-pretty">
          {text}
        </motion.p>
        {rows.length > 0 ? (
          <ul className="divide-y divide-line border-y border-line">
            {rows.map((row) => (
              <motion.li key={row.id} variants={reveal}>
                <Link to={row.href} className="-mx-3 flex items-center gap-4 rounded-lg px-3 py-3 transition-colors hover:bg-raised/60">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{row.title}</span>
                    <span className="block text-pretty text-ink-2">{row.detail}</span>
                  </span>
                  <span className="flex shrink-0 flex-col items-end gap-1">
                    {row.amount === null ? null : <span className="tabular-nums">{formatMoney(row.amount)}</span>}
                    {row.status ? <StatusPill status={row.status} /> : null}
                  </span>
                </Link>
              </motion.li>
            ))}
          </ul>
        ) : null}
        {note ? (
          <motion.p variants={reveal} className="text-pretty text-ink-2">
            {note}
          </motion.p>
        ) : null}
        {link ? (
          <motion.div variants={reveal}>
            <ButtonLink to={link.href}>
              {link.label}
              <ArrowRight weight="bold" className="size-3.5" />
            </ButtonLink>
          </motion.div>
        ) : null}
      </div>
    </motion.div>
  )
}
