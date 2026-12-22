import { create } from 'zustand'

export type ThemeChoice = 'system' | 'light' | 'dark'
export type Theme = 'light' | 'dark'

const STORAGE_KEY = 'duely-theme'
const prefersLight = window.matchMedia('(prefers-color-scheme: light)')
const prefersStill = window.matchMedia('(prefers-reduced-motion: reduce)')

const isChoice = (value: string | null): value is ThemeChoice =>
  value === 'system' || value === 'light' || value === 'dark'

function readChoice(): ThemeChoice {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    return isChoice(saved) ? saved : 'light'
  } catch {
    return 'light'
  }
}

const resolve = (choice: ThemeChoice): Theme =>
  choice === 'system' ? (prefersLight.matches ? 'light' : 'dark') : choice

function paint(theme: Theme) {
  document.documentElement.dataset.theme = theme
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#1a1a1a' : '#f4f4f4')
}

/** Repaint in a circle that grows from where the person clicked. */
function spread(theme: Theme, origin: { x: number; y: number }) {
  if (!document.startViewTransition || prefersStill.matches) return paint(theme)
  const radius = Math.hypot(Math.max(origin.x, innerWidth - origin.x), Math.max(origin.y, innerHeight - origin.y))
  const at = `at ${origin.x}px ${origin.y}px`
  void document
    .startViewTransition(() => paint(theme))
    .ready.then(() =>
      document.documentElement.animate(
        { clipPath: [`circle(0 ${at})`, `circle(${radius}px ${at})`] },
        { duration: 420, easing: 'cubic-bezier(0.3, 0, 0.1, 1)', pseudoElement: '::view-transition-new(root)' },
      ),
    )
    .catch(() => undefined)
}

interface ThemeStore {
  choice: ThemeChoice
  theme: Theme
  setChoice: (choice: ThemeChoice, origin?: { x: number; y: number }) => void
}

const firstChoice = readChoice()

export const useTheme = create<ThemeStore>()((set, get) => ({
  choice: firstChoice,
  theme: resolve(firstChoice),
  setChoice: (choice, origin) => {
    const theme = resolve(choice)
    if (theme !== get().theme) {
      if (origin) spread(theme, origin)
      else paint(theme)
    }
    try {
      localStorage.setItem(STORAGE_KEY, choice)
    } catch {
      // Private windows can refuse storage. The choice then lasts for this visit.
    }
    set({ choice, theme })
  },
}))

prefersLight.addEventListener('change', () => {
  const { choice, setChoice } = useTheme.getState()
  if (choice === 'system') setChoice('system')
})
