import { useEffect, useState } from 'react'
import { setServerTime } from '@/lib/clock'
import { refresh } from './queries'

/**
 * Live updates, shared by every open tab.
 *
 * A browser allows six connections to one site, and a live connection never ends. If each tab opened its own,
 * the sixth tab would freeze them all. So one tab holds the connection and tells the others what it hears.
 * The browser hands the lock to another tab when that one closes.
 */
type News = { type: 'state'; connected: boolean; skew: number } | { type: 'changed' } | { type: 'hello' }

const NAME = 'duely-live'

export function useLiveUpdates() {
  const [connected, setConnected] = useState(true)

  useEffect(() => {
    const channel = new BroadcastChannel(NAME)
    const leaving = new AbortController()
    let source: EventSource | undefined
    let state: News = { type: 'state', connected: false, skew: 0 }

    const hear = (news: News) => {
      if (news.type === 'changed') void refresh()
      if (news.type === 'state') {
        setServerTime(Date.now() + news.skew)
        setConnected(news.connected)
        if (news.connected) void refresh()
      }
      // A tab that has just opened asks how things stand.
      if (news.type === 'hello' && source) channel.postMessage(state)
    }
    const tell = (news: News) => {
      if (news.type === 'state') state = news
      hear(news)
      channel.postMessage(news)
    }

    const listen = () => {
      source = new EventSource('/api/live')
      source.addEventListener('ready', (event: MessageEvent<string>) =>
        tell({ type: 'state', connected: true, skew: Number(event.data) - Date.now() }),
      )
      source.addEventListener('changed', () => tell({ type: 'changed' }))
      source.addEventListener('error', () => tell({ type: 'state', connected: false, skew: 0 }))
    }

    channel.addEventListener('message', (event: MessageEvent<News>) => hear(event.data))
    channel.postMessage({ type: 'hello' } satisfies News)
    navigator.locks
      .request(NAME, { signal: leaving.signal }, () => {
        if (leaving.signal.aborted) return
        listen()
        return new Promise<void>((release) => leaving.signal.addEventListener('abort', () => release()))
      })
      .catch(() => undefined)

    return () => {
      leaving.abort()
      source?.close()
      channel.close()
    }
  }, [])

  return connected
}
