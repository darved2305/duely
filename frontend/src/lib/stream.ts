/**
 * An event stream that always comes back.
 *
 * A browser reconnects by itself when a connection drops, but gives up for good when the server answers with an
 * error, as a host does for a few seconds while a new version starts. So a stream that has closed is opened again.
 */
export function openStream(url: string, listeners: Record<string, (data: string) => void>, onLost: () => void, wait = 2000) {
  let source: EventSource
  let timer: ReturnType<typeof setTimeout> | undefined
  const open = () => {
    source = new EventSource(url)
    for (const [name, listener] of Object.entries(listeners)) {
      source.addEventListener(name, (event) => listener((event as MessageEvent<string>).data))
    }
    source.addEventListener('error', () => {
      onLost()
      if (source.readyState === 2) timer = setTimeout(open, wait)
    })
  }
  open()
  return () => {
    clearTimeout(timer)
    source.close()
  }
}
