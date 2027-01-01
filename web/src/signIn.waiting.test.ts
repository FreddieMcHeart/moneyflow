import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getCycle, putCategoryColour } from './api'
import { resetSignIn, startSignIn, tryAgain, useSignIn } from './signIn'
import { KATE, json } from './test/people'

const WAITING = { detail: 'no access', reason: 'waiting', email: KATE }
const STATE = { kind: 'waiting-role', email: KATE }

let answer: () => Response
const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  void input
  void init
  return answer()
})

const state = () => renderHook(() => useSignIn()).result
const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))
const refused = () => act(async () => void (await getCycle(undefined, 'UAH').catch(() => undefined)))

beforeEach(() => {
  vi.useFakeTimers()
  answer = () => json(WAITING, 403)
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('open', () => ({ closed: false, close: () => undefined }))
})

afterEach(() => {
  act(() => resetSignIn())
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('waiting for a role', () => {
  it('a 403 with reason "waiting" on a read gives waiting-role with the address', async () => {
    const s = state()
    await refused()
    expect(s.current).toEqual(STATE)
  })

  it('the same on a change', async () => {
    const s = state()
    await act(async () => void (await putCategoryColour('Food', '#aabbcc').catch(() => undefined)))
    expect(s.current).toEqual(STATE)
  })

  it('the sign-in poll gives waiting-role too', async () => {
    const s = state()
    const done = vi.fn()
    answer = () => json({ detail: 'sign in' }, 401)
    await refused()
    act(() => startSignIn(done))
    answer = () => json(WAITING, 403)
    await pass(1500)
    expect(s.current).toEqual(STATE)
    expect(done).not.toHaveBeenCalled()
  })
})

describe('tryAgain', () => {
  async function press(next: () => Response) {
    const s = state()
    const done = vi.fn()
    await refused()
    fetchMock.mockClear()
    answer = next
    await act(async () => void tryAgain(done))
    await pass(100)
    return { s, done }
  }
  const askedMeta = () => expect(fetchMock.mock.calls.map((c) => String(c[0]))).toEqual(['/api/meta'])

  it('200: back to ok, and onSignedIn is called once', async () => {
    const { s, done } = await press(() => json({ months: [] }))
    expect(s.current).toEqual({ kind: 'ok' })
    expect(done).toHaveBeenCalledTimes(1)
    askedMeta()
  })

  it('still waiting: stays', async () => {
    const { s, done } = await press(() => json(WAITING, 403))
    expect(s.current).toEqual(STATE)
    expect(done).not.toHaveBeenCalled()
    askedMeta()
  })

  it('closed: no access', async () => {
    const { s, done } = await press(() => json({ detail: 'no access', reason: 'closed' }, 403))
    askedMeta()
    expect(s.current).toEqual({ kind: 'no-access' })
    expect(done).not.toHaveBeenCalled()
  })

  it('401: the session ended', async () => {
    const { s, done } = await press(() => json({ detail: 'sign in' }, 401))
    askedMeta()
    expect(s.current).toEqual({ kind: 'ended', lost: false, waiting: false })
    expect(done).not.toHaveBeenCalled()
  })
})
