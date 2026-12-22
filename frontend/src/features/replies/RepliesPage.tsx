import { useNavigate, useParams, useSearchParams } from 'react-router'
import { useReplies } from '@/api/queries'
import type { ClaimKind, ReplyItem } from '@/api/types'
import { ListGroup, ListRow } from '@/components/layout/ListGroup'
import { SplitView } from '@/components/layout/SplitView'
import { Avatar } from '@/components/ui/Avatar'
import { Empty } from '@/components/ui/Empty'
import { Pill } from '@/components/ui/Pill'
import { type TabItem, Tabs } from '@/components/ui/Tabs'
import { joinList } from '@/lib/format'
import { claimLabels, claimTones } from '@/lib/statuses'
import { ReplyDetail } from './ReplyDetail'

type Filter = 'all' | 'waiting' | ClaimKind

const weight: ClaimKind[] = ['dispute', 'paid', 'promise', 'other']

/** One reply can say several things. The list shows the one that needs the most care. */
export const mainKind = (reply: ReplyItem) => weight.find((kind) => reply.statements.some((statement) => statement.kind === kind))

const matches = (reply: ReplyItem, filter: Filter) => {
  if (filter === 'all') return true
  return filter === 'waiting' ? reply.waiting.length > 0 : reply.statements.some((statement) => statement.kind === filter)
}

export function RepliesPage() {
  const { data: replies, error } = useReplies()
  const { id } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  if (error) return <Empty title="Replies could not be loaded">{error.message}</Empty>
  if (!replies) return null

  const filter = (params.get('show') as Filter | null) ?? 'all'
  const search = filter === 'all' ? '' : `?show=${filter}`
  const shown = replies.filter((reply) => matches(reply, filter))
  const current = replies.find((reply) => reply.id === id) ?? shown.find((reply) => reply.waiting.length > 0) ?? shown[0]
  const count = (value: Filter) => replies.filter((reply) => matches(reply, value)).length
  const tabs: TabItem<Filter>[] = [
    { value: 'all', label: 'All', count: count('all') },
    { value: 'waiting', label: 'Needs you', count: count('waiting') },
    ...(['promise', 'dispute', 'paid', 'other'] as const).map((kind) => ({ value: kind, label: claimLabels[kind], count: count(kind) })),
  ]

  return (
    <>
      <h1 className="sr-only">Replies</h1>
      <Tabs label="Which replies" items={tabs} value={filter} onChange={(value) => void navigate(value === 'all' ? '/replies' : `/replies?show=${value}`)} />
      {replies.length === 0 ? (
        <Empty title="No replies yet">Start follow-ups, and what customers write back appears here as it arrives.</Empty>
      ) : (
        <SplitView
          label="Replies"
          backTo={`/replies${search}`}
          showDetail={Boolean(id)}
          list={
            shown.length === 0 ? (
              <Empty title="Nothing here">No reply matches this filter.</Empty>
            ) : (
              <>
                <ListGroup title="Needs you" count={shown.filter((reply) => reply.waiting.length > 0).length}>
                  {shown.filter((reply) => reply.waiting.length > 0).map((reply) => <Row key={reply.id} reply={reply} active={reply === current} search={search} />)}
                </ListGroup>
                <ListGroup title="Handled" count={shown.filter((reply) => reply.waiting.length === 0).length}>
                  {shown.filter((reply) => reply.waiting.length === 0).map((reply) => <Row key={reply.id} reply={reply} active={reply === current} search={search} />)}
                </ListGroup>
              </>
            )
          }
          detail={current ? <ReplyDetail key={current.id} id={current.id} /> : null}
        />
      )}
    </>
  )
}

function Row({ reply, active, search }: { reply: ReplyItem; active: boolean; search: string }) {
  const kind = mainKind(reply)
  const about = joinList(reply.statements.map((statement) => statement.invoice_no)) || reply.invoice_no
  return (
    <ListRow to={`/replies/${reply.id}${search}`} active={active}>
      <Avatar name={reply.customer ?? '?'} />
      <span className="min-w-0 flex-1">
        <span className="flex items-center justify-between gap-2">
          <span className="truncate font-medium">{reply.customer ?? reply.from}</span>
          {kind ? <Pill tone={claimTones[kind]}>{claimLabels[kind]}</Pill> : reply.status === 'waiting' ? <Pill tone="gray">Reading</Pill> : <Pill tone="orange">Not read</Pill>}
        </span>
        <span className="block truncate text-sm text-ink-3">{about ?? 'No invoice known'}</span>
        <span className="mt-0.5 line-clamp-2 text-ink-2">{reply.text || reply.subject}</span>
      </span>
    </ListRow>
  )
}
