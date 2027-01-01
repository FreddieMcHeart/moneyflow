import '@testing-library/jest-dom/vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reportRefusal, resetSignIn } from '../signIn'
import { SignInGate } from './SignInGate'

const open = vi.fn((...args: unknown[]) => {
  void args
  return { closed: false, close: () => undefined } as unknown as Window
})

beforeEach(() => {
  open.mockClear()
  vi.stubGlobal('open', open)
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 401 })))
})

afterEach(() => {
  act(() => resetSignIn())
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const renderGate = () =>
  render(
    <SignInGate>
      <input aria-label="Page field" />
    </SignInGate>,
  )
const refuse = (status: number, detail = '', method = 'GET') => act(() => reportRefusal(status, detail, method))

function dialog(name: string): HTMLElement {
  const d = screen.queryByRole('dialog', { name })
  expect(d, 'dialog "' + name + '"').not.toBeNull()
  return d as HTMLElement
}

function button(name: string): HTMLElement {
  const b = screen.queryByRole('button', { name })
  expect(b, 'button "' + name + '"').not.toBeNull()
  return b as HTMLElement
}

const says = (el: HTMLElement, ...lines: string[]) => {
  for (const line of lines) expect(el).toHaveTextContent(line)
}

describe('SignInGate', () => {
  it('ok: the page only', () => {
    renderGate()
    expect(screen.getByLabelText('Page field')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('ended: the page and the dialog with the words of the board', () => {
    renderGate()
    refuse(401)
    const d = dialog('Your session ended')
    expect(d).toHaveAttribute('aria-modal', 'true')
    expect(d).toHaveClass('signin-dialog')
    expect(d.closest('.signin-layer')).not.toBeNull()
    says(d, 'Sign in with Google to go on.', 'What you typed on this page is still here.')
    expect(d).not.toHaveTextContent('Your last change was not saved.')
    expect(button('Sign in')).toHaveClass('btn', 'btn-primary')
    expect(screen.getByLabelText('Page field')).toBeInTheDocument()
  })

  it('ended with a lost change: the warning too', () => {
    renderGate()
    refuse(401, '', 'PUT')
    const d = dialog('Your session ended')
    says(d, 'Sign in with Google to go on.', 'What you typed on this page is still here.', 'Your last change was not saved.', 'Save it again after you sign in.')
    expect(button('Sign in')).toHaveClass('btn-primary')
  })

  it('waiting: after "Sign in", the new words and "Open the tab again" opens it again', () => {
    vi.useFakeTimers()
    renderGate()
    refuse(401)
    fireEvent.click(button('Sign in'))
    const d = dialog('Waiting for the sign-in')
    says(d, 'Finish it in the new tab.', 'This page goes on by itself.')
    expect(screen.queryByRole('button', { name: 'Sign in' })).toBeNull()
    const again = button('Open the tab again')
    expect(again).toHaveClass('btn', 'btn-secondary')
    fireEvent.click(again)
    expect(open.mock.calls).toEqual([['/?gcp-iap-mode=DO_SESSION_REFRESH'], ['/?gcp-iap-mode=DO_SESSION_REFRESH']])
  })

  it('focus goes to the button, Tab stays there, Escape does nothing', async () => {
    const user = userEvent.setup()
    renderGate()
    refuse(401)
    const b = button('Sign in')
    expect(b).toHaveFocus()
    await user.tab()
    expect(b).toHaveFocus()
    await user.tab({ shift: true })
    expect(b).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(dialog('Your session ended')).toBeInTheDocument()
  })

  it('a popover under the dialog hears neither its keys nor a press in it', async () => {
    const heard = vi.fn()
    document.addEventListener('keydown', heard)
    document.addEventListener('mousedown', heard)
    try {
      const user = userEvent.setup()
      renderGate()
      refuse(401)
      await user.keyboard('{Escape}')
      await user.tab()
      await user.click(button('Sign in'))
      expect(open).toHaveBeenCalledTimes(1)
      expect(heard).not.toHaveBeenCalled()
    } finally {
      document.removeEventListener('keydown', heard)
      document.removeEventListener('mousedown', heard)
    }
  })

  it('a change refused while the dialog waits: the warning shows at once', () => {
    vi.useFakeTimers()
    renderGate()
    refuse(401)
    fireEvent.click(button('Sign in'))
    expect(screen.queryByRole('alert')).toBeNull()
    refuse(401, '', 'PUT')
    const d = dialog('Waiting for the sign-in')
    says(d, 'Your last change was not saved.', 'Save it again after you sign in.')
    expect(screen.queryByRole('alert')).toHaveTextContent('Your last change was not saved.')
  })

  it('the lines of the dialog are its description', () => {
    renderGate()
    refuse(401)
    expect(dialog('Your session ended')).toHaveAccessibleDescription('Sign in with Google to go on. What you typed on this page is still here.')
  })

  it('a button that was disabled and lost the focus before the dialog gets it back', () => {
    renderGate()
    const field = screen.getByLabelText('Page field')
    field.focus()
    field.blur() // a browser does this to a focused button that becomes disabled
    refuse(401)
    act(() => resetSignIn())
    expect(field).toHaveFocus()
  })

  it('waiting: focus is on "Open the tab again"', () => {
    vi.useFakeTimers()
    renderGate()
    refuse(401)
    fireEvent.click(button('Sign in'))
    expect(button('Open the tab again')).toHaveFocus()
  })

  it('opened over another focused element: focus goes back after the sign-in', async () => {
    vi.useFakeTimers()
    renderGate()
    const field = screen.getByLabelText('Page field')
    field.focus()
    refuse(401)
    expect(button('Sign in')).toHaveFocus()
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 200 })))
    fireEvent.click(button('Sign in'))
    await act(async () => void (await vi.advanceTimersByTimeAsync(1500)))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(field).toHaveFocus()
  })

  it('no access: a full page instead of the children', () => {
    renderGate()
    refuse(403, 'no access')
    expect(screen.queryByText('This account has no access')).not.toBeNull()
    says(document.body, "This Google account can't open MoneyFlow.", 'If you need access, ask an owner.')
    expect(button('Use another account')).toHaveClass('btn', 'btn-primary')
    expect(screen.queryByLabelText('Page field')).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('"Use another account" goes to the address that clears the login cookie', () => {
    const went: string[] = []
    const go = (to: string | URL) => void went.push(String(to))
    vi.stubGlobal('location', {
      assign: go,
      replace: go,
      set href(to: string) {
        go(to)
      },
    })
    renderGate()
    refuse(403, 'no access')
    fireEvent.click(button('Use another account'))
    expect(went).toEqual(['/?gcp-iap-mode=CLEAR_LOGIN_COOKIE'])
  })
})
