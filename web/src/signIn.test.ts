import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reportRefusal, resetSignIn, startSignIn, useSignIn } from './signIn'

const REFRESH = '/?gcp-iap-mode=DO_SESSION_REFRESH'
const ENDED = { kind: 'ended', lost: false, waiting: false }

const answer = (status: number, detail = '') =>
  new Response(JSON.stringify(status === 200 ? { months: [] } : { detail }), {
    status,
    headers: { 'content-type': 'application/json' },
  })

let meta: () => Response | Promise<Response>
const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
  void input
  void init
  return Promise.resolve().then(() => meta())
})
let tab: { closed: boolean; close: ReturnType<typeof vi.fn> }
const open = vi.fn((...args: unknown[]) => {
  void args
  return tab as unknown as Window | null
})
const reload = vi.fn()

const state = () => renderHook(() => useSignIn()).result
const refuse = (status: number, detail = '', method = 'GET') => act(() => reportRefusal(status, detail, method))
const start = (done: () => void = () => undefined) => act(() => startSignIn(done))
const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))

beforeEach(() => {
  vi.useFakeTimers()
  meta = () => answer(401)
  tab = { closed: false, close: vi.fn() }
  fetchMock.mockClear()
  open.mockClear()
  reload.mockClear()
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('open', open)
  vi.stubGlobal('location', { href: 'http://localhost/', reload })
})

afterEach(() => {
  act(() => resetSignIn())
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('reportRefusal', () => {
  it('401 on a read: ended, nothing lost, not waiting', () => {
    const s = state()
    refuse(401)
    expect(s.current).toEqual(ENDED)
  })

  it.each(['PUT', 'POST', 'PATCH', 'DELETE'])('401 on %s: the change is lost', (method) => {
    const s = state()
    refuse(401, '', method)
    expect(s.current).toEqual({ kind: 'ended', lost: true, waiting: false })
  })

  it('no access stays after a late 401', () => {
    const s = state()
    refuse(403, 'no access')
    refuse(401)
    expect(s.current).toEqual({ kind: 'no-access' })
  })

  it('lost stays true after a later GET 401', () => {
    const s = state()
    refuse(401, '', 'PUT')
    refuse(401, '', 'GET')
    expect(s.current).toEqual({ kind: 'ended', lost: true, waiting: false })
  })

  it('a 401 while waiting keeps waiting, and a change then is lost', () => {
    const s = state()
    refuse(401)
    start()
    refuse(401)
    expect(s.current).toEqual({ kind: 'ended', lost: false, waiting: true })
    refuse(401, '', 'PUT')
    expect(s.current).toEqual({ kind: 'ended', lost: true, waiting: true })
  })

  it('403 "no access": no access', () => {
    const s = state()
    refuse(403, 'no access')
    expect(s.current).toEqual({ kind: 'no-access' })
  })

  it.each([
    [403, 'request from another site'],
    [403, 'wrong host'],
    [500, 'no access'],
    [404, 'no such month'],
  ])('%i "%s" changes nothing', (status, detail) => {
    const s = state()
    refuse(status, detail, 'PUT')
    expect(s.current).toEqual({ kind: 'ok' })
  })
})

describe('startSignIn', () => {
  it('opens exactly one URL, with no window features', () => {
    refuse(401)
    start()
    expect(open.mock.calls).toEqual([[REFRESH]])
    expect(reload).not.toHaveBeenCalled()
  })

  it('a blocked tab (null) reloads the page', () => {
    open.mockImplementationOnce(() => null)
    refuse(401)
    start()
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('is waiting while the tab is open', () => {
    const s = state()
    refuse(401)
    start()
    expect(s.current).toEqual({ kind: 'ended', lost: false, waiting: true })
  })

  it('asks /api/meta every second, with the XMLHttpRequest header', async () => {
    refuse(401)
    start()
    await pass(3500)
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(3)
    expect(fetchMock.mock.calls.length).toBeLessThanOrEqual(4)
    for (const [input, init] of fetchMock.mock.calls) {
      expect(String(input)).toBe('/api/meta')
      expect(new Headers(init?.headers).get('x-requested-with')).toBe('XMLHttpRequest')
    }
  })

  it('a slow answer: no second call until the first one ends', async () => {
    let finish: (r: Response) => void = () => undefined
    meta = () => new Promise<Response>((resolve) => (finish = resolve))
    refuse(401)
    start()
    await pass(10_000)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    meta = () => answer(401)
    await act(async () => finish(answer(401)))
    await pass(1500)
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2)
  })

  it('200: closes the tab, state ok, calls onSignedIn once, stops asking, forgets lost', async () => {
    const s = state()
    const done = vi.fn()
    meta = () => answer(200)
    refuse(401, '', 'PUT')
    start(done)
    await pass(1500)
    expect(tab.close).toHaveBeenCalledTimes(1)
    expect(s.current).toEqual({ kind: 'ok' })
    expect(done).toHaveBeenCalledTimes(1)
    const calls = fetchMock.mock.calls.length
    await pass(5000)
    expect(fetchMock).toHaveBeenCalledTimes(calls)
    refuse(401)
    expect(s.current).toEqual(ENDED)
  })

  it('403 "no access" from /api/meta: no access', async () => {
    const s = state()
    const done = vi.fn()
    meta = () => answer(403, 'no access')
    refuse(401)
    start(done)
    await pass(1500)
    expect(s.current).toEqual({ kind: 'no-access' })
    expect(done).not.toHaveBeenCalled()
  })

  it('503 and a network error: keeps asking until 200', async () => {
    const s = state()
    const done = vi.fn()
    const answers = [
      () => answer(503),
      () => Promise.reject(new TypeError('Failed to fetch')),
      () => answer(401),
      () => answer(200),
    ]
    meta = () => (answers.shift() ?? (() => answer(200)))()
    refuse(401)
    start(done)
    await pass(10_000)
    expect(fetchMock).toHaveBeenCalledTimes(4)
    expect(s.current).toEqual({ kind: 'ok' })
    expect(done).toHaveBeenCalledTimes(1)
  })

  it('tab closed, the last check answers 200: signed in', async () => {
    const s = state()
    const done = vi.fn()
    refuse(401)
    start(done)
    await pass(2500)
    tab.closed = true
    meta = () => answer(200)
    await pass(2000)
    expect(s.current).toEqual({ kind: 'ok' })
    expect(done).toHaveBeenCalledTimes(1)
  })

  it('tab closed, the last check answers 401: not waiting, one more call at most', async () => {
    const s = state()
    refuse(401)
    start()
    await pass(2500)
    const before = fetchMock.mock.calls.length
    tab.closed = true
    await pass(5000)
    expect(s.current).toEqual(ENDED)
    expect(fetchMock).toHaveBeenCalledTimes(before + 1)
  })

  it('after 5 minutes: stops asking, not waiting', async () => {
    const s = state()
    refuse(401)
    start()
    await pass(299_000)
    expect(s.current).toEqual({ kind: 'ended', lost: false, waiting: true })
    await pass(3000)
    expect(s.current).toEqual(ENDED)
    const calls = fetchMock.mock.calls.length
    await pass(10_000)
    expect(fetchMock).toHaveBeenCalledTimes(calls)
  })

  it('called twice: one round runs, only the new callback is called', async () => {
    const first = vi.fn()
    const second = vi.fn()
    refuse(401)
    start(first)
    start(second)
    await pass(5500)
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(4)
    expect(fetchMock.mock.calls.length).toBeLessThanOrEqual(6)
    meta = () => answer(200)
    await pass(1500)
    expect(second).toHaveBeenCalledTimes(1)
    expect(first).not.toHaveBeenCalled()
  })

  it('called twice: the first tab is closed, the second stays open', () => {
    refuse(401)
    start()
    const old = tab
    tab = { closed: false, close: vi.fn() }
    start()
    expect(old.close).toHaveBeenCalledTimes(1)
    expect(tab.close).not.toHaveBeenCalled()
  })
})
