import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, getMeta, getPeople, setRole } from './api'
import { resetSignIn } from './signIn'
import { ALEX, KATE, SAM, board, json } from './test/people'

afterEach(() => {
  resetSignIn()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

function stub(body: unknown, status = 200) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    void input
    void init
    return json(body, status)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('people in api.ts', () => {
  it('getPeople is GET /api/people', async () => {
    const fn = stub(board())
    await expect(getPeople()).resolves.toEqual(board())
    expect(fn).toHaveBeenCalledTimes(1)
    expect(String(fn.mock.calls[0]?.[0])).toBe('/api/people')
    expect(fn.mock.calls[0]?.[1]?.method ?? 'GET').toBe('GET')
    expect(new Headers(fn.mock.calls[0]?.[1]?.headers).get('x-requested-with')).toBe('XMLHttpRequest')
  })

  it('setRole is PUT /api/people/{encoded address} with the role', async () => {
    const saved = { email: 'a+b@example.com', role: 'editor', listed: true, you: false }
    const fn = stub(saved)
    await expect(setRole('a+b@example.com', 'editor').catch((e: unknown) => String(e))).resolves.toEqual(saved)
    const [input, init] = fn.mock.calls[0] ?? []
    expect(String(input)).toBe('/api/people/a%2Bb%40example.com')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(String(init?.body))).toEqual({ role: 'editor' })
    expect(new Headers(init?.headers).get('content-type')).toBe('application/json')
    expect(new Headers(init?.headers).get('x-requested-with')).toBe('XMLHttpRequest')
  })

  it('setRole throws the refusal of the server', async () => {
    stub({ detail: 'at least one owner must stay' }, 409)
    const got = await setRole(SAM, 'editor').catch((e: unknown) => e)
    expect(got).toBeInstanceOf(ApiError)
    expect(got).toMatchObject({ status: 409, detail: 'at least one owner must stay' })
  })
})

// The mock list lives in memory: the test that changes it is the last one.
describe('mock mode', () => {
  const mock = () => {
    vi.stubEnv('VITE_MOCK', '1')
    return stub({}, 500)
  }
  const roles = async () => (await getPeople()).map((p) => [p.email, p.role, p.listed, p.you])

  it('me is an owner with the People page', async () => {
    const fn = mock()
    expect((await getMeta()).me).toMatchObject({ email: SAM, role: 'owner', people: true })
    expect(fn).not.toHaveBeenCalled()
  })

  it('the list is the five of the board', async () => {
    const fn = mock()
    expect(await roles()).toEqual(board().map((p) => [p.email, p.role, p.listed, p.you]))
    expect(fn).not.toHaveBeenCalled()
  })

  it('setRole changes the list in memory', async () => {
    const fn = mock()
    await expect(setRole(KATE, 'editor').catch((e: unknown) => String(e))).resolves.toMatchObject({ email: KATE, role: 'editor' })
    await setRole(ALEX, 'closed').catch(() => undefined)
    const after = new Map((await getPeople()).map((p) => [p.email, p.role]))
    expect([after.get(KATE), after.get(ALEX)]).toEqual(['editor', 'closed'])
    expect(fn).not.toHaveBeenCalled()
  })
})
