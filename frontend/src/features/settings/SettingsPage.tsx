import type { MouseEvent } from 'react'
import { pages } from '@/app/pages'
import { PageHeader } from '@/components/layout/PageHeader'
import { cx } from '@/lib/cx'
import { type Theme, type ThemeChoice, useTheme } from '@/lib/theme'

const choices: readonly { value: ThemeChoice; label: string; shows: readonly Theme[] }[] = [
  { value: 'light', label: 'Light', shows: ['light'] },
  { value: 'dark', label: 'Dark', shows: ['dark'] },
  { value: 'system', label: 'System', shows: ['light', 'dark'] },
]

/** A small drawing of the app. It carries its own theme, so it never changes. */
function Preview({ theme, half }: { theme: Theme; half: boolean }) {
  return (
    <span data-theme={theme} className={cx('flex h-full bg-canvas p-2 pr-0', half ? 'w-1/2' : 'w-full')}>
      <span className="flex flex-1 gap-2 overflow-hidden rounded-l-md border border-r-0 border-line bg-surface p-2">
        <span className="flex w-1/4 flex-col gap-1.5">
          <span className="h-1.5 rounded-full bg-ink" />
          <span className="h-1.5 rounded-full bg-raised-strong" />
          <span className="h-1.5 rounded-full bg-raised-strong" />
        </span>
        <span className="flex flex-1 items-end gap-1.5">
          <span className="h-2/5 flex-1 rounded-sm bg-green" />
          <span className="h-4/5 flex-1 rounded-sm bg-blue" />
          <span className="h-3/5 flex-1 rounded-sm bg-orange" />
        </span>
      </span>
    </span>
  )
}

function Appearance() {
  const choice = useTheme((state) => state.choice)
  const setChoice = useTheme((state) => state.setChoice)

  const pick = (value: ThemeChoice) => (event: MouseEvent) => {
    /* A keyboard press has no pointer position, so start from the card itself. */
    const box = event.currentTarget.getBoundingClientRect()
    setChoice(value, { x: event.clientX || box.left + box.width / 2, y: event.clientY || box.top + box.height / 2 })
  }

  return (
    <div role="radiogroup" aria-label="Appearance" className="grid gap-4 sm:grid-cols-3">
      {choices.map(({ value, label, shows }) => {
        const active = value === choice
        return (
          <button key={value} type="button" role="radio" aria-checked={active} onClick={pick(value)} className="group rounded-xl text-left">
            <span
              className={cx(
                'flex h-28 overflow-hidden rounded-xl border transition-shadow',
                active ? 'border-blue ring-2 ring-blue' : 'border-line-strong group-hover:border-ink-3',
              )}
            >
              {shows.map((theme) => (
                <Preview key={theme} theme={theme} half={shows.length > 1} />
              ))}
            </span>
            <span className={cx('mt-2 block', active ? 'font-medium' : 'text-ink-2')}>{label}</span>
          </button>
        )
      })}
    </div>
  )
}

export function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" icon={pages.settings.icon} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <section className="mx-auto max-w-3xl p-6">
          <h2 className="mb-4 text-lg font-semibold">Appearance</h2>
          <Appearance />
        </section>
      </div>
    </>
  )
}
