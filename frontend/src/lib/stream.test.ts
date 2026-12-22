import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { openStream } from './stream'

class FakeSource extends EventTarget {
  static all: FakeSource[] = []
  readyState = 1
  constructor(readonly url: string) {
    super()
    FakeSource.all.push(this)
  }
  close() {
    this.readyState = 2
  }
  fail(readyState: number) {
    this.readyState = readyState
    this.dispatchEvent(new Event('error'))
  }
}

beforeEach(() => {
  FakeSource.all = []
  vi.useFakeTimers()
  vi.stubGlobal('EventSource', FakeSource)
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('a stream the browser gave up on is opened again and still delivers', () => {
  const heard: string[] = []
  const lost = vi.fn()
  openStream('/live', { changed: () => heard.push('changed') }, lost)
  FakeSource.all[0]?.fail(2)
  vi.advanceTimersByTime(2000)
  expect(FakeSource.all).toHaveLength(2)
  FakeSource.all[1]?.dispatchEvent(new Event('changed'))
  expect(heard).toEqual(['changed'])
  expect(lost).toHaveBeenCalledOnce()
})

test('a short drop is left to the browser, and a closed page stays closed', () => {
  const close = openStream('/live', {}, () => {})
  FakeSource.all[0]?.fail(0)
  vi.advanceTimersByTime(5000)
  expect(FakeSource.all).toHaveLength(1)
  FakeSource.all[0]?.fail(2)
  close()
  vi.advanceTimersByTime(5000)
  expect(FakeSource.all).toHaveLength(1)
})
