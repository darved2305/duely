import { EnvelopeSimple } from '@phosphor-icons/react'
import { useCallback, useEffect, useMemo, useRef } from 'react'
import { useNavigate, useParams } from 'react-router'
import { useAttention, useOverview } from '@/api/queries'
import type { AttentionItem, Reply } from '@/api/types'
import { ListGroup, ListRow } from '@/components/layout/ListGroup'
import { SplitView } from '@/components/layout/SplitView'
import { Avatar } from '@/components/ui/Avatar'
import { Empty } from '@/components/ui/Empty'
import { CaseView } from '@/features/case/CaseView'
import { formatMoney } from '@/lib/format'
import { attentionOrder, statuses } from '@/lib/statuses'
import { AllClear } from './AllClear'
import { StrayReply } from './StrayReply'

export function AttentionPage() {
  const { data, error } = useAttention()
  const overview = useOverview().data
  const { id } = useParams()
  const navigate = useNavigate()

  const groups = useMemo(
    () => attentionOrder.map((status) => ({ status, items: data?.items.filter((item) => item.status === status) ?? [] })),
    [data],
  )
  const strays = data?.strays ?? []
  const order = [...groups.flatMap((group) => group.items.map((item) => item.number)), ...strays.map((stray) => stray.id)]
  const current = id && order.includes(id) ? id : order[0]
  const stray = strays.find((item) => item.id === current)

  const step = useCallback(
    (by: 1 | -1) => {
      const next = order[order.indexOf(current ?? '') + by]
      if (next) void navigate(`/attention/${next}`)
    },
    [order, current, navigate],
  )

  /* J and K move through the list, as in most mail apps. */
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLElement && event.target.closest('input, select, textarea, [role="dialog"]')
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return
      if (event.key === 'j') step(1)
      if (event.key === 'k') step(-1)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [step])

  /* A decided case leaves the list. The next one takes its place, wherever the decision was made. */
  const place = useRef(0)
  const at = id ? order.indexOf(id) : -1
  useEffect(() => {
    if (at >= 0) place.current = at
    else if (id && data) void navigate(order.length ? `/attention/${order[Math.min(place.current, order.length - 1)]}` : '/attention', { replace: true })
  }, [at, id, data, order, navigate])

  if (error) return <Empty title="This could not be loaded">{error.message}</Empty>
  if (!data || !overview) return null
  if (order.length === 0) return <AllClear overview={overview} />

  return (
    <>
      <h1 className="sr-only">Needs attention</h1>
      <SplitView
        label="Waiting for a decision"
        backTo="/attention"
        showDetail={Boolean(id)}
        list={
          <>
            {groups.map(({ status, items }) => (
              <ListGroup key={status} title={statuses[status].plural} count={items.length}>
                {items.map((item) => (
                  <CaseRow key={item.number} item={item} active={item.number === current} />
                ))}
              </ListGroup>
            ))}
            <ListGroup title="From someone unknown" count={strays.length}>
              {strays.map((item) => (
                <StrayRow key={item.id} reply={item} active={item.id === current} />
              ))}
            </ListGroup>
          </>
        }
        detail={
          stray ? <StrayReply key={stray.id} reply={stray} /> : current ? <CaseView key={current} number={current} /> : null
        }
      />
    </>
  )
}

function CaseRow({ item, active }: { item: AttentionItem; active: boolean }) {
  const said = item.last_reply?.text
  return (
    <ListRow to={`/attention/${item.number}`} active={active}>
      <Avatar name={item.customer} />
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-2">
          <span className="truncate font-medium">{item.customer}</span>
          <span className="shrink-0 text-sm tabular-nums">{formatMoney(item.balance)}</span>
        </span>
        <span className="block text-sm text-ink-3">{item.number}</span>
        <span className="mt-0.5 line-clamp-2 text-ink-2">{said && item.status !== 'promise_missed' ? `“${said}”` : item.reason}</span>
      </span>
    </ListRow>
  )
}

function StrayRow({ reply, active }: { reply: Reply; active: boolean }) {
  return (
    <ListRow to={`/attention/${reply.id}`} active={active}>
      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-raised text-ink-2">
        <EnvelopeSimple weight="fill" className="size-4" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{reply.from}</span>
        <span className="line-clamp-2 text-ink-2">{reply.text || reply.subject}</span>
      </span>
    </ListRow>
  )
}
