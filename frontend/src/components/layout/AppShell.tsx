import { useEffect } from 'react'
import { Outlet, useLocation } from 'react-router'
import { useLiveUpdates } from '@/api/live'
import { pageAt } from '@/app/pages'
import { useUi } from '@/app/ui'
import { Overlay } from '@/components/ui/Overlay'
import { StartPanel } from '@/features/follow-ups/StartPanel'
import { Notice } from './Notice'
import { Rail } from './Rail'
import { SearchPalette } from './SearchPalette'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'

export function AppShell() {
  const { pathname } = useLocation()
  const { sidebarOpen, sidebarHidden, setSidebarHidden, setSidebarOpen, setSearchOpen } = useUi()
  const connected = useLiveUpdates()

  useEffect(() => {
    document.title = `${pageAt(pathname).label} · Duely`
    setSidebarOpen(false)
  }, [pathname, setSidebarOpen])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== 'k' || !(event.metaKey || event.ctrlKey)) return
      event.preventDefault()
      setSearchOpen(true)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [setSearchOpen])

  return (
    <div className="flex h-full bg-canvas">
      <a href="#main" className="sr-only z-50 rounded-lg bg-ink px-3 py-2 text-surface focus:not-sr-only focus:absolute focus:top-2 focus:left-2">
        Skip to content
      </a>
      <Rail />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden bg-surface md:my-2 md:mr-2 md:rounded-xl md:border md:border-line">
        <TopBar connected={connected} />
        <div className="flex min-h-0 flex-1">
          {sidebarHidden ? null : (
            <div className="hidden w-60 shrink-0 border-r border-line lg:block">
              <Sidebar onHide={() => setSidebarHidden(true)} />
            </div>
          )}
          <main id="main" tabIndex={-1} className="flex min-w-0 flex-1 flex-col outline-none">
            <Outlet />
          </main>
        </div>
      </div>
      <Overlay open={sidebarOpen} onClose={() => setSidebarOpen(false)} label="Menu" shape="drawer">
        <Sidebar onHide={() => setSidebarOpen(false)} />
      </Overlay>
      <StartPanel />
      <SearchPalette />
      <Notice />
    </div>
  )
}
