import { Play } from '@phosphor-icons/react'
import { usePlaybook, useStartChasing } from '@/api/queries'
import type { Overview } from '@/api/types'
import { Button, ButtonLink } from '@/components/ui/Button'
import { formatMoneyShort, joinList, plural } from '@/lib/format'

/** What a person sees when there is nothing to decide: before the first chase, and after the last decision. */
export function AllClear({ overview }: { overview: Overview }) {
  const waiting = overview.statuses.not_started
  const started = Object.keys(overview.statuses).length > 1
  return waiting && !started ? <BeforeStart count={waiting.count} balance={waiting.balance} /> : <NothingToDo overview={overview} />
}

export function BeforeStart({ count, balance }: { count: number; balance: number }) {
  const playbook = usePlaybook()
  const start = useStartChasing()
  return (
    <div className="flex flex-1 items-center overflow-y-auto">
      <div className="mx-auto w-full max-w-2xl p-6">
        <p className="text-ink-2">{plural(count, 'invoice')} past due</p>
        <h1 className="mt-1 text-5xl font-semibold tracking-tight tabular-nums">{formatMoneyShort(balance)}</h1>
        <ol className="mt-10 flex border-t border-line max-sm:flex-col">
          {playbook?.steps.map((step) => (
            <li key={step.number} className="flex-1 border-line py-4 max-sm:border-b sm:pr-4">
              <p className="text-sm text-ink-3">Day {step.day}</p>
              <p className="font-medium">{step.name}</p>
            </li>
          ))}
          <li className="flex-1 py-4">
            <p className="text-sm text-ink-3">Day {playbook?.silence_day}</p>
            <p className="font-medium">Still silent? You decide</p>
          </li>
        </ol>
        <p className="mt-4 max-w-lg text-pretty text-ink-2">
          The agent emails each customer, reads every reply and stops as soon as someone promises, disputes or says they paid. Anything that needs a decision comes here.
        </p>
        <Button variant="primary" className="mt-6 h-10 px-4 text-base" disabled={start.isPending} onClick={() => start.mutate({})}>
          <Play weight="fill" className="size-4" />
          Start chasing {plural(count, 'invoice')}
        </Button>
      </div>
    </div>
  )
}

function NothingToDo({ overview }: { overview: Overview }) {
  const { chasing, promised } = overview.statuses
  const busy = [chasing && `chasing ${plural(chasing.count, 'invoice')}`, promised && `waiting for ${plural(promised.count, 'promise')}`].filter((part) => typeof part === 'string')
  return (
    <div className="flex flex-1 items-center justify-center p-6 text-center">
      <div className="max-w-md">
        <h1 className="text-3xl font-semibold tracking-tight">Nothing needs you</h1>
        <p className="mt-2 text-pretty text-ink-2">{busy.length ? `The agent is ${joinList(busy)}. New cases appear here by themselves.` : 'Every invoice is settled.'}</p>
        <ButtonLink to="/activity" className="mt-5">
          See what the agent is doing
        </ButtonLink>
      </div>
    </div>
  )
}
