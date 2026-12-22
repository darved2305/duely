import { Plus, SidebarSimple } from '@phosphor-icons/react'
import { Link, NavLink, useLocation, useSearchParams } from 'react-router'
import { useOverview } from '@/api/queries'
import { type Page, pages } from '@/app/pages'
import { useUi } from '@/app/ui'
import { Button, IconButton } from '@/components/ui/Button'
import { toneText } from '@/components/ui/Pill'
import { cx } from '@/lib/cx'
import { statuses, statusOrder } from '@/lib/statuses'
import { ClockCard } from './ClockCard'

const row = 'flex h-9 items-center gap-2.5 rounded-lg px-2.5 transition-colors'
const idle = 'text-ink-2 hover:bg-raised/60 hover:text-ink'

function PageLink({ page, count }: { page: Page; count?: number }) {
  const PageIcon = page.icon
  return (
    <NavLink to={page.path} end={page.path === '/'} className={({ isActive }) => cx(row, isActive ? 'bg-raised text-ink' : idle)}>
      <PageIcon weight="fill" className="size-[17px] shrink-0" />
      <span className="truncate">{page.label}</span>
      {count ? <span className="ml-auto text-sm tabular-nums">{count}</span> : null}
    </NavLink>
  )
}

function StatusLinks() {
  const groups = useOverview().data?.statuses ?? {}
  const { pathname } = useLocation()
  const [params] = useSearchParams()
  const current = pathname === pages.invoices.path ? params.get('status') : null
  const shown = statusOrder.filter((status) => groups[status])
  if (shown.length === 0) return null

  return (
    <section>
      <h2 className="flex h-8 items-center px-2.5 text-sm text-ink-3">Where invoices stand</h2>
      <ul>
        {shown.map((status) => {
          const { plural: label, tone, icon: StatusIcon } = statuses[status]
          return (
            <li key={status}>
              <Link to={`/invoices?status=${status}`} aria-current={current === status ? 'page' : undefined} className={cx(row, current === status ? 'bg-raised text-ink' : idle)}>
                <StatusIcon weight="fill" className={cx('size-[17px] shrink-0', toneText[tone])} />
                <span className="truncate">{label}</span>
                <span className="ml-auto text-sm tabular-nums">{groups[status]?.count}</span>
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function Sidebar({ onHide }: { onHide: () => void }) {
  const overview = useOverview().data
  const openStart = useUi((state) => state.openStart)

  return (
    <div className="flex h-full flex-col">
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-3">
        <div>
          <div className="mb-2 flex items-center justify-between pl-2.5">
            <p className="text-lg font-semibold">Receivables</p>
            <IconButton label="Hide the sidebar" onClick={onHide}>
              <SidebarSimple className="size-[18px]" />
            </IconButton>
          </div>
          <Button className="h-9 w-full justify-start" onClick={() => openStart()}>
            <Plus weight="bold" className="size-3.5" />
            Start follow-ups
          </Button>
        </div>
        <nav aria-label="Main" className="-mt-1 flex flex-col gap-0.5">
          <PageLink page={pages.today} />
          <PageLink page={pages.attention} count={overview?.needs_attention} />
          <PageLink page={pages.invoices} />
          <PageLink page={pages.activity} />
          <PageLink page={pages.replies} />
          <PageLink page={pages.payments} count={overview?.payments_open} />
          <PageLink page={pages.followUps} />
          <PageLink page={pages.customers} />
        </nav>
        <nav aria-label="The agent" className="flex flex-col gap-0.5">
          <h2 className="flex h-8 items-center px-2.5 text-sm text-ink-3">The agent</h2>
          <PageLink page={pages.ask} />
          <PageLink page={pages.learned} />
        </nav>
        <StatusLinks />
      </div>
      <div className="p-3 pt-0">
        <ClockCard />
      </div>
    </div>
  )
}
