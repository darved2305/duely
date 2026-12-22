import { MagnifyingGlass } from '@phosphor-icons/react'
import { Link, NavLink } from 'react-router'
import { type Page, pages } from '@/app/pages'
import { useUi } from '@/app/ui'
import { Mark } from '@/components/ui/Mark'
import { cx } from '@/lib/cx'

const item = 'flex size-9 items-center justify-center rounded-lg transition-colors'
const idle = 'text-ink-2 hover:bg-raised-strong/70 hover:text-ink'

function RailLink({ page }: { page: Page }) {
  const PageIcon = page.icon
  return (
    <NavLink
      to={page.path}
      end={page.path === '/'}
      title={page.label}
      aria-label={page.label}
      className={({ isActive }) => cx(item, isActive ? 'bg-raised-strong text-ink' : idle)}
    >
      <PageIcon weight="fill" className="size-[18px]" />
    </NavLink>
  )
}

export function Rail() {
  const setSearchOpen = useUi((state) => state.setSearchOpen)
  return (
    <nav aria-label="Shortcuts" className="hidden w-14 shrink-0 flex-col items-center gap-1.5 py-3 md:flex">
      <Link to="/" aria-label="Duely, go to Today" className="mb-3 rounded-[10px]">
        <Mark className="size-9" />
      </Link>
      {[pages.today, pages.attention, pages.invoices, pages.activity, pages.ask].map((page) => (
        <RailLink key={page.path} page={page} />
      ))}
      <button type="button" title="Search" aria-label="Search" onClick={() => setSearchOpen(true)} className={cx(item, idle)}>
        <MagnifyingGlass weight="bold" className="size-[18px]" />
      </button>
      <div className="mt-auto flex flex-col items-center gap-2">
        <RailLink page={pages.settings} />
        <span title="Meera, accounts receivable" className="flex size-8 items-center justify-center rounded-full bg-[#fbd3a1] text-sm font-semibold text-[#7a3e00]">
          M
        </span>
      </div>
    </nav>
  )
}
