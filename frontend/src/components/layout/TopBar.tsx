import { ChatsCircle, Export, List, MagnifyingGlass, Moon, SidebarSimple, Sun } from '@phosphor-icons/react'
import type { MouseEvent } from 'react'
import { Link, useLocation } from 'react-router'
import { useAgent, useInvoices, useOverview } from '@/api/queries'
import type { AgentState as State } from '@/api/types'
import { pageAt, pages } from '@/app/pages'
import { useUi } from '@/app/ui'
import { Button, ButtonLink, IconButton } from '@/components/ui/Button'
import { downloadCsv } from '@/lib/csv'
import { cx } from '@/lib/cx'
import { plural } from '@/lib/format'
import { statuses } from '@/lib/statuses'
import { useTheme } from '@/lib/theme'

function ThemeToggle() {
  const theme = useTheme((state) => state.theme)
  const setChoice = useTheme((state) => state.setChoice)
  const next = theme === 'dark' ? 'light' : 'dark'

  const toggle = (event: MouseEvent<HTMLButtonElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    setChoice(next, { x: box.left + box.width / 2, y: box.top + box.height / 2 })
  }

  return (
    <IconButton label={`Switch to ${next} theme`} onClick={toggle} className="border border-line-strong">
      {theme === 'dark' ? <Sun weight="fill" className="size-4" /> : <Moon weight="fill" className="size-4" />}
    </IconButton>
  )
}

/** The most important true thing about the agent right now. */
function agentState(connected: boolean, agent: State | undefined, reading: number): { text: string; tone: 'good' | 'busy' | 'bad' } {
  if (!connected) return { text: 'Reconnecting', tone: 'bad' }
  if (!agent) return { text: 'Loading', tone: 'busy' }
  if (agent.workers === 0) return { text: 'The agent is not running', tone: 'bad' }
  if (agent.inbox === 'not set up') return { text: 'No inbox set up', tone: 'bad' }
  if (agent.models.length === 0) return { text: 'No AI model set up', tone: 'bad' }
  if (agent.inbox !== 'watching') return { text: 'Opening the inbox', tone: 'busy' }
  if (reading > 0) return { text: `Reading ${plural(reading, 'reply', 'replies')}`, tone: 'busy' }
  return { text: 'Watching the inbox', tone: 'good' }
}

function AgentState({ connected }: { connected: boolean }) {
  const { text, tone } = agentState(connected, useAgent().data, useOverview().data?.reading_now ?? 0)
  return (
    <p role="status" className="flex items-center gap-2 text-sm whitespace-nowrap text-ink-2 max-lg:sr-only">
      <span className={cx('size-2 rounded-full', { good: 'bg-green', busy: 'animate-pulse bg-orange', bad: 'bg-red' }[tone])} />
      {text}
    </p>
  )
}

function ExportButton() {
  const invoices = useInvoices().data ?? []
  const open = invoices.filter((invoice) => invoice.balance > 0 && invoice.status !== 'closed')
  const save = () =>
    downloadCsv('open-invoices.csv', [
      ['Invoice', 'Customer', 'Due', 'Billed', 'Open', 'Status', 'Why'],
      ...open.map((invoice) => [invoice.number, invoice.customer, invoice.due_on, invoice.amount, invoice.balance, statuses[invoice.status].label, invoice.reason]),
    ])
  return (
    <Button className="max-xl:hidden" title="Download open invoices for Excel" disabled={open.length === 0} onClick={save}>
      <Export weight="bold" className="size-4" />
      Export
    </Button>
  )
}

export function TopBar({ connected }: { connected: boolean }) {
  const { pathname } = useLocation()
  const { sidebarHidden, setSearchOpen, setSidebarOpen, setSidebarHidden } = useUi()

  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line px-4">
      <IconButton label="Open menu" onClick={() => setSidebarOpen(true)} className="-ml-1 lg:hidden">
        <List weight="bold" className="size-[18px]" />
      </IconButton>
      {sidebarHidden ? (
        <IconButton label="Show the sidebar" onClick={() => setSidebarHidden(false)} className="-ml-1 max-lg:hidden">
          <SidebarSimple className="size-[18px]" />
        </IconButton>
      ) : null}
      <div className="flex min-w-0 flex-1 items-center gap-1.5">
        <Link to="/" className="hidden text-ink-2 hover:text-ink sm:inline">
          Receivables
        </Link>
        <span aria-hidden className="hidden text-ink-3 sm:inline">
          /
        </span>
        <span className="truncate font-medium">{pageAt(pathname).label}</span>
      </div>
      <button
        type="button"
        onClick={() => setSearchOpen(true)}
        className="hidden h-9 w-full max-w-96 items-center gap-2 rounded-lg bg-raised pr-1.5 pl-3 text-ink-2 transition-colors hover:text-ink md:flex"
      >
        <MagnifyingGlass weight="bold" className="size-4" />
        <span className="truncate">Search customers and invoices</span>
        <kbd className="ml-auto rounded-md border border-line-strong bg-raised-strong px-1.5 py-0.5 font-sans text-xs text-ink">⌘K</kbd>
      </button>
      <div className="flex flex-1 items-center justify-end gap-3">
        <AgentState connected={connected} />
        <IconButton label="Search" onClick={() => setSearchOpen(true)} className="md:hidden">
          <MagnifyingGlass weight="bold" className="size-4" />
        </IconButton>
        <ExportButton />
        <ButtonLink to={pages.ask.path} variant="primary" className="max-sm:hidden">
          <ChatsCircle weight="fill" className="size-4" />
          Ask the agent
        </ButtonLink>
        <ThemeToggle />
      </div>
    </header>
  )
}
