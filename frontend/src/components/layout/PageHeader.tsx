import type { Icon } from '@phosphor-icons/react'
import type { ReactNode } from 'react'

export function PageHeader({ title, detail, icon: TitleIcon, children }: { title: string; detail?: string; icon?: Icon; children?: ReactNode }) {
  return (
    <div className="flex min-h-14 shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-6 py-2">
      {TitleIcon ? <TitleIcon weight="fill" className="size-[18px] text-ink-2" /> : null}
      <h1 className="text-lg font-semibold">{title}</h1>
      {detail ? <p className="text-ink-2">{detail}</p> : null}
      {children ? <div className="ml-auto flex items-center gap-2">{children}</div> : null}
    </div>
  )
}
