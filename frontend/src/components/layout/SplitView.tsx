import { ArrowLeft } from '@phosphor-icons/react'
import { type ReactNode, useEffect, useRef } from 'react'
import { Link, useLocation } from 'react-router'
import { cx } from '@/lib/cx'

interface SplitViewProps {
  label: string
  list: ReactNode
  detail: ReactNode
  /** On small screens only one side shows at a time. */
  showDetail: boolean
  backTo: string
}

export function SplitView({ label, list, detail, showDetail, backTo }: SplitViewProps) {
  const { pathname } = useLocation()
  const pane = useRef<HTMLDivElement>(null)

  useEffect(() => {
    pane.current?.scrollTo(0, 0)
  }, [pathname])

  return (
    <div className="flex min-h-0 flex-1">
      <section aria-label={label} className={cx('w-full shrink-0 overflow-y-auto border-line md:w-[340px] md:border-r xl:w-[380px]', showDetail && 'hidden md:block')}>
        {list}
      </section>
      <div ref={pane} className={cx('min-w-0 flex-1 overflow-y-auto', !showDetail && 'hidden md:block')}>
        <Link to={backTo} className="flex h-11 items-center gap-2 border-b border-line px-5 text-ink-2 md:hidden">
          <ArrowLeft weight="bold" className="size-4" />
          Back to the list
        </Link>
        {detail}
      </div>
    </div>
  )
}
