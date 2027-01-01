import '@testing-library/jest-dom/vitest'
import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetSignIn } from './signIn'
import { CHRIS, EDITOR_ME, KATE, SAM, board, fakeServer, person, renderApp, settle, shown, stubBrowser } from './test/people'

let server = fakeServer()

beforeEach(() => {
  localStorage.clear()
  resetSignIn()
  server = fakeServer()
  stubBrowser((input: RequestInfo | URL, init?: RequestInit) => server.fetch(input, init))
})

afterEach(() => {
  cleanup()
  resetSignIn()
  vi.unstubAllGlobals()
})

const PLACES = [
  ['the sidebar', 'aside.sidebar'],
  ["the phone's topbar", 'header.topbar'],
] as const

function find(selector: string): HTMLElement | null {
  const place = document.querySelector<HTMLElement>(selector)
  if (!place) return null
  const q = within(place)
  return q.queryByRole('link', { name: /People/ }) ?? q.queryByRole('button', { name: /People/ })
}

const people = (selector: string) => shown(() => find(selector), 'People in ' + selector)
const before = (a: Element, b: Element) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
const heading = (name: string | RegExp) => screen.queryByRole('heading', { name })

describe('the People link', () => {
  it('in the sidebar: under the list of pages, above Collapse', async () => {
    renderApp('/')
    const link = await people('aside.sidebar')
    expect(screen.getByRole('navigation', { name: 'Main' })).not.toContainElement(link)
    expect(before(link, screen.getByRole('button', { name: 'Collapse sidebar' }))).toBe(true)
  })

  it("in the phone's topbar: left of the theme toggle", async () => {
    renderApp('/')
    const link = await people('header.topbar')
    const header = document.querySelector<HTMLElement>('header.topbar') as HTMLElement
    expect(before(link, within(header).getByTestId('theme-toggle'))).toBe(true)
  })

  it.each(PLACES)('in %s opens People', async (_place, selector) => {
    const user = userEvent.setup()
    renderApp('/')
    await user.click(await people(selector))
    await shown(() => heading('People'), 'heading "People"')
  })

  it.each(PLACES)('in %s: the badge counts the people who wait', async (_place, selector) => {
    server.people = [...board(), person('dana@example.com', 'waiting')]
    renderApp('/')
    const link = await people(selector)
    await waitFor(() => expect(link.textContent?.replace(/\D/g, '')).toBe('2'))
  })

  it.each(PLACES)('in %s: no badge when nobody waits', async (_place, selector) => {
    server.people = [person(SAM, 'owner', { you: true }), person(CHRIS, 'editor', { listed: false })]
    renderApp('/')
    const link = await people(selector)
    await waitFor(() => expect(server.gets('/api/people')).toBeGreaterThan(0))
    await settle()
    expect(link.textContent).not.toMatch(/\d/)
  })

  it('the badge goes when the last waiting person gets a role', async () => {
    const user = userEvent.setup()
    renderApp('/people')
    const link = await people('aside.sidebar')
    await waitFor(() => expect(link.textContent?.replace(/\D/g, '')).toBe('1'))
    const g = await shown(() => screen.queryByRole('radiogroup', { name: KATE }), 'radiogroup of ' + KATE)
    await user.click(within(g).getByRole('radio', { name: 'Editor' }))
    await waitFor(() => expect(find('aside.sidebar')?.textContent).not.toMatch(/\d/))
  })

  it.each([
    ['an editor', EDITOR_ME],
    ['local mode', { email: 'local', role: 'owner', people: false }],
  ])('%s: no link, and /api/people is not asked', async (_who, me) => {
    server.me = me
    renderApp('/')
    await shown(() => heading(/cycle$/), 'This cycle')
    await settle()
    for (const [, selector] of PLACES) expect(find(selector)).toBeNull()
    expect(server.gets('/api/people')).toBe(0)
  })
})

describe('the address /people', () => {
  it('an owner sees People', async () => {
    renderApp('/people')
    await shown(() => heading('People'), 'heading "People"')
    expect(heading(/cycle$/)).toBeNull()
  })

  it('an editor sees This cycle, and /api/people is not asked', async () => {
    server.me = EDITOR_ME
    renderApp('/people')
    await shown(() => heading(/cycle$/), 'This cycle')
    expect(heading('People')).toBeNull()
    expect(server.gets('/api/people')).toBe(0)
  })

  it('while meta loads: neither page; then People', async () => {
    let answer: () => void = () => undefined
    const gate = new Promise<void>((done) => (answer = done))
    stubBrowser(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input) === '/api/meta') await gate
      return server.fetch(input, init)
    })
    renderApp('/people')
    await settle()
    expect(heading('People')).toBeNull()
    expect(heading(/cycle$/)).toBeNull()
    expect(server.asked.map((a) => a.url).filter((u) => u.startsWith('/api/cycle') || u === '/api/people')).toEqual([])
    answer()
    await shown(() => heading('People'), 'heading "People"')
  })
})
