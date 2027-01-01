import '@testing-library/jest-dom/vitest'
import { cleanup, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetSignIn } from '../signIn'
import { fakeServer, renderApp, shown, stubBrowser } from '../test/people'

let server = fakeServer()

beforeEach(() => {
  resetSignIn()
  server = fakeServer()
  stubBrowser((input: RequestInfo | URL, init?: RequestInit) => server.fetch(input, init))
})

afterEach(() => {
  cleanup()
  resetSignIn()
  vi.unstubAllGlobals()
})

const change = (seq: number, at: string, who?: string | null) => ({
  seq,
  transaction_id: 'tx',
  old: { category: 'Rent', subcategory: null },
  new: { category: 'Fun', subcategory: null },
  source: 'app',
  created_at: at,
  ...(who === undefined ? {} : { who }),
})

async function lines(): Promise<string[]> {
  const user = userEvent.setup()
  renderApp('/transactions')
  await shown(() => screen.queryByRole('heading', { name: 'To review' }), 'To review')
  await user.click(screen.getAllByRole('button', { name: 'Edit category' })[0] as HTMLElement)
  const editor = screen.getByRole('dialog', { name: 'Change category' })
  await shown(() => within(editor).queryAllByText(/^2099-01-/)[0] ?? null, 'a history line')
  return [...editor.querySelectorAll('.tx-history-line')].map((l) => l.textContent ?? '')
}

describe('change history: who made the change', () => {
  it.each(['alex@example.com', 'local', 'command line'])('the time is followed by "%s"', async (who) => {
    server.history = [change(1, '2099-01-22T09:10:00', who)]
    const [line] = await lines()
    expect(line).toContain('2099-01-22 09:10 · ' + who)
  })

  it.each([
    ['null', null],
    ['empty', ''],
    ['missing', undefined],
  ])('a line with a %s name has no name and no dot, next to one with a name', async (_what, who) => {
    server.history = [change(2, '2099-01-22T09:10:00', 'alex@example.com'), change(1, '2099-01-20T14:05:00', who)]
    const [named, unnamed] = await lines()
    expect(named).toContain('2099-01-22 09:10 · alex@example.com')
    expect(unnamed).toMatch(/^2099-01-20 14:05 Rent/)
    expect(unnamed).not.toContain('·')
  })
})
