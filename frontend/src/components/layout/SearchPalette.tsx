import { type Icon, MagnifyingGlass, Receipt, UsersThree } from '@phosphor-icons/react'
import { type KeyboardEvent, useState } from 'react'
import { useNavigate } from 'react-router'
import { useInvoices } from '@/api/queries'
import type { TrackedInvoice } from '@/api/types'
import { pages } from '@/app/pages'
import { useUi } from '@/app/ui'
import { Overlay } from '@/components/ui/Overlay'
import { cx } from '@/lib/cx'
import { formatMoney } from '@/lib/format'
import { statuses } from '@/lib/statuses'

interface Result {
  id: string
  title: string
  detail: string
  icon: Icon
  href: string
}

const MOST = 8

function search(invoices: TrackedInvoice[], query: string): Result[] {
  const words = query.trim().toLowerCase()
  const toPages = Object.values(pages)
    .filter((page) => page.label.toLowerCase().includes(words))
    .map((page) => ({ id: page.path, title: page.label, detail: 'Page', icon: page.icon, href: page.path }))
  if (!words) return toPages
  const found = invoices
    .filter((invoice) => `${invoice.number} ${invoice.customer} ${invoice.contact_name}`.toLowerCase().includes(words))
    .map((invoice) => ({
      id: invoice.number,
      title: `${invoice.number}, ${invoice.customer}`,
      detail: `${formatMoney(invoice.balance)}, ${statuses[invoice.status].label.toLowerCase()}`,
      icon: Receipt,
      href: `/invoices/${invoice.number}`,
    }))
  const customers = [...new Map(invoices.map((invoice) => [invoice.customer_slug, invoice.customer]))]
    .filter(([, name]) => name.toLowerCase().includes(words))
    .map(([slug, name]) => ({ id: slug, title: name, detail: 'Customer', icon: UsersThree, href: `/customers/${slug}` }))
  return [...customers, ...found, ...toPages].slice(0, MOST)
}

export function SearchPalette() {
  const open = useUi((state) => state.searchOpen)
  const setOpen = useUi((state) => state.setSearchOpen)
  return (
    <Overlay open={open} onClose={() => setOpen(false)} label="Search" shape="palette">
      <SearchBody onDone={() => setOpen(false)} />
    </Overlay>
  )
}

function SearchBody({ onDone }: { onDone: () => void }) {
  const invoices = useInvoices().data ?? []
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const results = search(invoices, query)

  const go = (result: Result | undefined) => {
    if (!result) return
    onDone()
    void navigate(result.href)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    const step = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0
    if (step && results.length) {
      event.preventDefault()
      setActive((active + step + results.length) % results.length)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      go(results[active])
    }
  }

  return (
    <>
      <div className="flex items-center gap-3 border-b border-line px-4">
        <MagnifyingGlass weight="bold" className="size-4 text-ink-3" />
        <input
          autoFocus
          role="combobox"
          aria-expanded
          aria-controls="search-results"
          aria-activedescendant={results[active] ? `result-${results[active].id}` : undefined}
          aria-label="Search customers, invoices and pages"
          placeholder="Search customers and invoices"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value)
            setActive(0)
          }}
          onKeyDown={onKeyDown}
          className="h-13 flex-1 bg-transparent text-lg outline-none"
        />
      </div>
      {results.length === 0 ? <p className="px-4 py-6 text-center text-ink-2">Nothing matches “{query}”</p> : null}
      <ul id="search-results" role="listbox" aria-label="Results" className="overflow-y-auto p-2 empty:hidden">
        {results.map(({ icon: ResultIcon, ...result }, index) => (
          <li
            key={result.id}
            id={`result-${result.id}`}
            role="option"
            aria-selected={index === active}
            onPointerMove={() => setActive(index)}
            onClick={() => go(results[index])}
            className={cx('flex h-10 cursor-pointer items-center gap-3 rounded-lg px-3', index === active && 'bg-raised')}
          >
            <ResultIcon weight="fill" className="size-4 shrink-0 text-ink-2" />
            <span className="truncate">{result.title}</span>
            <span className="ml-auto shrink-0 text-sm text-ink-3 tabular-nums">{result.detail}</span>
          </li>
        ))}
      </ul>
    </>
  )
}
