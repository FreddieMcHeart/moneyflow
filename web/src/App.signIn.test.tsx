import '@testing-library/jest-dom/vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import accounts from './mocks/accounts.json'
import cashEdits from './mocks/cash-edits.json'
import categories from './mocks/categories.json'
import cycle from './mocks/cycle.json'
import meta from './mocks/meta.json'
import months from './mocks/months.json'
import plan from './mocks/plan.json'
import transactions from './mocks/transactions.json'
import transfers from './mocks/transfers.json'
import { resetSignIn } from './signIn'
import { NO_BANK } from './test/bankLoad'
import { pickOption } from './test/select'

const DATA: Record<string, unknown> = {
  '/api/accounts': accounts,
  '/api/bank-load': NO_BANK,
  '/api/cash-edits': cashEdits,
  '/api/categories': categories,
  '/api/cycle': cycle,
  '/api/meta': meta,
  '/api/months': months,
  '/api/plan': plan,
  '/api/transactions': transactions,
  '/api/transfers': transfers,
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

/** null: every request is answered with its mock data; else every request gets this refusal. */
let refusal: { status: number; detail: string } | null = null
let asked: string[] = []
let refused = 0

const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
  const url = String(input)
  asked.push(url)
  if (refusal) {
    refused += 1
    return json({ detail: refusal.detail }, refusal.status)
  }
  const path = url.split('?')[0] as string
  if (path.endsWith('/history')) return json([])
  return path in DATA ? json(DATA[path]) : json({ detail: 'not found' }, 404)
})

const countOf = (list: string[], url: string) => list.filter((u) => u === url).length

beforeEach(() => {
  resetSignIn()
  refusal = null
  asked = []
  refused = 0
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('open', () => ({ closed: false, close: () => undefined }))
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    media: '',
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }))
})

afterEach(() => {
  cleanup() // first: a page that is still mounted would ask again and set the state
  resetSignIn()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const renderApp = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )

const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))

describe('a refusal is asked once', () => {
  it.each([
    [401, 'sign in'],
    [403, 'no access'],
    [403, 'wrong host'],
    [404, 'no open cycle'],
  ])('%i "%s" is not retried', async (status, detail) => {
    vi.useFakeTimers()
    refusal = { status, detail }
    renderApp('/')
    await pass(20_000)
    expect(asked.length).toBeGreaterThan(0)
    for (const url of new Set(asked)) expect(countOf(asked, url), url).toBe(1)
  })
})

describe('the states in the app', () => {
  it('no access: no sidebar and no tab bar', async () => {
    refusal = { status: 403, detail: 'no access' }
    renderApp('/')
    await waitFor(() => expect(screen.queryByText('This account has no access')).not.toBeNull())
    expect(screen.queryByRole('navigation')).toBeNull()
  })

  it('after the sign-in every active query is loaded again', async () => {
    renderApp('/transactions')
    await screen.findByRole('heading', { name: 'To review' })
    await waitFor(() => expect(countOf(asked, '/api/accounts')).toBe(1))
    const active = [...new Set(asked)]
    expect(active.length).toBeGreaterThan(1)

    vi.useFakeTimers()
    vi.setSystemTime(Date.now() + 61_000) // younger data is not loaded again on focus
    refusal = { status: 401, detail: 'sign in' }
    act(() => void window.dispatchEvent(new Event('visibilitychange')))
    await pass(100)
    const signIn = screen.queryByRole('button', { name: 'Sign in' })
    expect(signIn, 'button "Sign in"').not.toBeNull()

    refusal = null
    asked = []
    fireEvent.click(signIn as HTMLElement)
    await pass(2000)
    expect(screen.queryByRole('dialog', { name: 'Your session ended' })).toBeNull()
    for (const url of active) expect(countOf(asked, url), url).toBeGreaterThan(0)
    expect(countOf(asked, '/api/meta'), 'the check and the reload').toBeGreaterThan(1)
  })
})

describe('what was typed stays when the page is loaded again and gets a 401', () => {
  /** The session ends, and coming back to the window loads the page's queries again. */
  async function endSession() {
    vi.useFakeTimers()
    vi.setSystemTime(Date.now() + 61_000) // younger data is not loaded again on focus
    refusal = { status: 401, detail: 'sign in' }
    act(() => void window.dispatchEvent(new Event('visibilitychange')))
    await pass(10_000)
    expect(refused, 'the page asked again and was refused').toBeGreaterThan(0)
  }

  it('the Plan editor', async () => {
    const user = userEvent.setup()
    renderApp('/plan')
    const grid = await screen.findByRole('region', { name: 'Plan ahead' })
    await user.click(within(grid).getByRole('button', { name: /Food/ }))
    await user.click(within(grid).getByRole('button', { name: /^Edit Groceries, 2099-03/ }))
    const amount = screen.getByRole('textbox', { name: /^Amount for / })
    await user.clear(amount)
    await user.type(amount, '4321')
    await endSession()
    expect(screen.queryByRole('textbox', { name: /^Amount for / })).not.toBeNull()
    expect(screen.getByRole('textbox', { name: /^Amount for / })).toHaveValue('4321')
  })

  it('the transaction editor', async () => {
    const user = userEvent.setup()
    renderApp('/transactions')
    await screen.findByRole('heading', { name: 'To review' })
    await user.click(screen.getAllByRole('button', { name: 'Edit category' })[0] as HTMLElement)
    const editor = screen.getByRole('dialog', { name: 'Change category' })
    await waitFor(() => expect(asked).toContain('/api/categories'))
    await pickOption(user, within(editor).getByRole('combobox', { name: 'Category' }), 'Fun')
    await endSession()
    const still = screen.queryByRole('dialog', { name: 'Change category' })
    expect(still).not.toBeNull()
    expect(within(still as HTMLElement).getByRole('combobox', { name: 'Category', hidden: true })).toHaveTextContent('Fun')
  })

  it('the transfer form on Accounts', async () => {
    const user = userEvent.setup()
    renderApp('/accounts')
    const note = await screen.findByPlaceholderText('optional note')
    await user.type(note, 'typed note')
    await user.type(screen.getByLabelText(/^Amount/), '123')
    await endSession()
    expect(screen.queryByPlaceholderText('optional note')).not.toBeNull()
    expect(screen.getByPlaceholderText('optional note')).toHaveValue('typed note')
    expect(screen.getByLabelText(/^Amount/)).toHaveValue('123')
  })

  it('a name field on Categories', async () => {
    const user = userEvent.setup()
    renderApp('/categories')
    await user.click(await screen.findByRole('button', { name: 'Rename Fun' }))
    const name = screen.getByRole('textbox', { name: 'New name of Fun' })
    await user.clear(name)
    await user.type(name, 'Leisure')
    await endSession()
    expect(screen.queryByRole('textbox', { name: 'New name of Fun' })).not.toBeNull()
    expect(screen.getByRole('textbox', { name: 'New name of Fun' })).toHaveValue('Leisure')
  })
})
