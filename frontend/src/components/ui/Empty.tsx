import type { ReactNode } from 'react'

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mx-auto flex max-w-sm flex-col items-center gap-1 px-6 py-16 text-center">
      <p className="font-medium">{title}</p>
      {children ? <div className="text-pretty text-ink-2">{children}</div> : null}
    </div>
  )
}
