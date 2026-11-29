import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, getCycle, getMeta } from './api'
import cycleAll from './mocks/cycle.ALL.json'
import cycleUah from './mocks/cycle.json'
import cycleUsd from './mocks/cycle.USD.json'
import meta from './mocks/meta.json'

function okResponse(body: unknown) {
  return { ok: true, status: 200, json: async () => body }
}

function stubFetch(response: unknown) {
  const fetchMock = vi.fn(async () => response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function calledUrl(fetchMock: ReturnType<typeof stubFetch>): URL {
  const first = fetchMock.mock.calls[0] as unknown as [string | URL | Request]
  return new URL(String(first[0]), 'http://localhost')
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

describe('getMeta', () => {
  it('calls the meta route', async () => {
    const fetchMock = stubFetch(okResponse(meta))
    await getMeta().catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(calledUrl(fetchMock).pathname).toBe('/api/meta')
  })

  it('returns the parsed body on 2xx', async () => {
    stubFetch(okResponse(meta))
    await expect(getMeta()).resolves.toEqual(meta)
  })
})

describe('getCycle', () => {
  it('sends month and currency as query params', async () => {
    const fetchMock = stubFetch(okResponse(cycleUsd))
    await getCycle('2099-01', 'USD').catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.pathname).toBe('/api/cycle')
    expect(url.searchParams.get('month')).toBe('2099-01')
    expect(url.searchParams.get('currency')).toBe('USD')
  })

  it('leaves month out when it is undefined', async () => {
    const fetchMock = stubFetch(okResponse(cycleUah))
    await getCycle(undefined, 'UAH').catch(() => undefined)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const url = calledUrl(fetchMock)
    expect(url.searchParams.has('month')).toBe(false)
    expect(url.searchParams.get('currency')).toBe('UAH')
  })

  it('returns the parsed body on 2xx', async () => {
    stubFetch(okResponse(cycleUah))
    await expect(getCycle('2099-01', 'UAH')).resolves.toEqual(cycleUah)
  })

  it('throws an ApiError with status and detail on a 404', async () => {
    stubFetch({ ok: false, status: 404, json: async () => ({ detail: 'no such month' }) })
    const err = await getCycle('2000-01', 'UAH').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(404)
    expect((err as ApiError).detail).toBe('no such month')
  })
})

describe('VITE_MOCK', () => {
  it.each([
    ['UAH', cycleUah],
    ['USD', cycleUsd],
    ['ALL', cycleAll],
  ] as const)('answers getCycle for %s from the mock file without fetch', async (currency, expected) => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await expect(getCycle(undefined, currency)).resolves.toEqual(expected)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('answers getMeta from the mock file without fetch', async () => {
    vi.stubEnv('VITE_MOCK', '1')
    const fetchMock = stubFetch(okResponse({}))
    await expect(getMeta()).resolves.toEqual(meta)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
