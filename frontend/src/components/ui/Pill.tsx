import type { ReactNode } from 'react'
import type { Tone } from '@/lib/tones'
import { cx } from '@/lib/cx'

const tones: Record<Tone, string> = {
  blue: 'bg-blue/14 text-blue-ink',
  green: 'bg-green/16 text-green-ink',
  orange: 'bg-orange/14 text-orange-ink',
  purple: 'bg-purple/16 text-purple-ink',
  red: 'bg-red/13 text-red-ink',
  gray: 'bg-raised text-ink-2',
}

export const toneFill: Record<Tone, string> = {
  blue: 'bg-blue',
  green: 'bg-green',
  orange: 'bg-orange',
  purple: 'bg-purple',
  red: 'bg-red',
  gray: 'bg-gray',
}

export const toneText: Record<Tone, string> = {
  blue: 'text-blue',
  green: 'text-green',
  orange: 'text-orange',
  purple: 'text-purple',
  red: 'text-red',
  gray: 'text-ink-3',
}

export function Pill({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={cx('inline-flex h-6 shrink-0 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium whitespace-nowrap', tones[tone])}>
      <span className={cx('size-1.5 rounded-full', toneFill[tone])} />
      {children}
    </span>
  )
}
