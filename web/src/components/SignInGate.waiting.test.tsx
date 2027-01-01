import '@testing-library/jest-dom/vitest'
import { cleanup, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetSignIn } from '../signIn'
import { KATE, fakeServer, json, renderApp, shown, stubBrowser } from '../test/people'

const WAITING = { detail: 'no access', reason: 'waiting', email: KATE }
const TITLE = "You don't have a role yet"

let server = fakeServer()
/** What every request gets; null: the data. */
let refusal: { body: unknown; status: number } | null

beforeEach(() => {
  resetSignIn()
  server = fakeServer()
  refusal = { body: WAITING, status: 403 }
  server.override = () => (refusal ? json(refusal.body, refusal.status) : undefined)
  stubBrowser((input: RequestInfo | URL, init?: RequestInit) => server.fetch(input, init))
})

afterEach(() => {
  cleanup()
  resetSignIn()
  vi.unstubAllGlobals()
})

const title = (name: string) => shown(() => screen.queryByRole('heading', { name }), 'heading "' + name + '"')
const button = (name: string) => shown(() => screen.queryByRole('button', { name }), 'button "' + name + '"')

async function pressTryAgain(next: typeof refusal) {
  const user = userEvent.setup()
  renderApp('/')
  const b = await button('Try again')
  refusal = next
  await user.click(b)
}

describe('the waiting page', () => {
  it('shows the words of the board instead of the app', async () => {
    renderApp('/')
    await title(TITLE)
    for (const line of [
      'You signed in as ' + KATE + '.',
      'An owner of MoneyFlow has to give you a role.',
      'After that, press Try again.',
    ])
      expect(document.body).toHaveTextContent(line)
    expect(screen.queryByRole('navigation')).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(await button('Try again')).toHaveClass('btn', 'btn-primary')
    expect(await button('Use another account')).toHaveClass('btn', 'btn-secondary')
  })

  it('"Use another account" clears the login cookie', async () => {
    const went: string[] = []
    const user = userEvent.setup()
    renderApp('/')
    const b = await button('Use another account')
    await title(TITLE)
    vi.stubGlobal('location', { assign: (to: string) => void went.push(to) })
    await user.click(b)
    expect(went).toEqual(['/?gcp-iap-mode=CLEAR_LOGIN_COOKIE'])
  })

  it('Try again, and there is a role now: the app is loaded', async () => {
    await pressTryAgain(null)
    await shown(() => screen.queryByRole('heading', { name: /cycle$/ }), 'This cycle')
    expect(screen.queryByRole('heading', { name: TITLE })).toBeNull()
  })

  it('Try again, still waiting: the page stays and meta was asked', async () => {
    const asked = () => server.gets('/api/meta')
    const user = userEvent.setup()
    renderApp('/')
    const b = await button('Try again')
    const before = asked()
    await user.click(b)
    await vi.waitFor(() => expect(asked()).toBe(before + 1))
    expect(screen.queryByRole('heading', { name: TITLE })).not.toBeNull()
  })

  it('Try again, closed meanwhile: the no-access page', async () => {
    await pressTryAgain({ body: { detail: 'no access', reason: 'closed' }, status: 403 })
    await title('This account has no access')
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
  })

  it('Try again, the session ended: the sign-in dialog', async () => {
    await pressTryAgain({ body: { detail: 'sign in' }, status: 401 })
    await shown(() => screen.queryByRole('dialog', { name: 'Your session ended' }), 'dialog "Your session ended"')
  })
})
