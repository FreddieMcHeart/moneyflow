import '@testing-library/jest-dom/vitest'
import { cleanup, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { vi } from 'vitest'
import { resetSignIn } from '../signIn'
import {
  ALEX, BELLA, CHRIS, EDITOR_ME, KATE, SAM, choice, fakeServer, json, person, radio, renderApp, row, settle, shown, stubBrowser,
} from '../test/people'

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

const FOOTER = 'To add a person, add the address to the list on the Mac. Then it shows up here and waits for a role.'
const ONLY_OWNER = 'The only owner. To change this, make someone else an owner first.'

const text = (t: string) => shown(() => screen.queryByText(t), 'text "' + t + '"')

/** The card of a group: the smallest element around its title that holds a choice. */
async function group(title: string): Promise<HTMLElement> {
  let el = await text(title)
  while (!el.querySelector('[role="radiogroup"]') && el.parentElement) el = el.parentElement
  return el
}

const addresses = (el: HTMLElement) =>
  within(el).getAllByRole('radiogroup').map((g) => [KATE, SAM, ALEX, BELLA, CHRIS].find((e) => within(el).queryByRole('radiogroup', { name: e }) === g))

const checked = (g: HTMLElement) => within(g).getAllByRole('radio').filter((r) => r.getAttribute('aria-checked') === 'true' || (r as HTMLInputElement).checked === true).map((r) => r.textContent || r.getAttribute('aria-label') || (r as HTMLInputElement).value)

async function open() {
  const user = userEvent.setup()
  renderApp('/people')
  return user
}

const dialog = (name: string) => shown(() => screen.queryByRole('dialog', { name }), 'dialog "' + name + '"')

describe('PeopleScreen: what is shown', () => {
  it('has the title, the subtitle and the line on how to add a person', async () => {
    await open()
    await shown(() => screen.queryByRole('heading', { name: 'People' }), 'heading "People"')
    await text('Who can open MoneyFlow and what they can do')
    await text(FOOTER)
  })

  it.each([
    ['Waiting for a role', [KATE]],
    ['Have access', [SAM, ALEX]],
    ['No access', [BELLA, CHRIS]],
  ])('group "%s": its people in the server order, and their count', async (title, emails) => {
    await open()
    const card = await group(title)
    expect(addresses(card)).toEqual(emails)
    expect(card).toHaveTextContent(new RegExp(title + '\\s*' + emails.length))
  })

  it('an empty group is not shown', async () => {
    server.people = [person(SAM, 'owner', { you: true }), person(ALEX, 'editor')]
    await open()
    await group('Have access')
    expect(screen.queryByText('Waiting for a role')).toBeNull()
    expect(screen.queryByText('No access')).toBeNull()
  })

  it.each([
    [KATE, 'Signs in, but sees no data. Choose a role.'],
    [SAM, ONLY_OWNER],
    [ALEX, 'Sees and changes everything except this page'],
    [BELLA, "Can't see any data"],
    [CHRIS, "Can't sign in any more. The role counts again if the address comes back."],
  ])('the line of %s', async (email, line) => {
    await open()
    expect(within(await row(email)).queryByText(line)).not.toBeNull()
  })

  it('the chip "you" is on the own row only', async () => {
    await open()
    expect(within(await row(SAM)).queryByText('you')).not.toBeNull()
    expect(screen.getAllByText('you')).toHaveLength(1)
  })

  it('the chip "not on the list" is on the row of a person who is not listed', async () => {
    await open()
    expect(within(await row(CHRIS)).queryByText('not on the list')).not.toBeNull()
    expect(screen.getAllByText('not on the list')).toHaveLength(1)
  })

  it.each([
    [SAM, 'Owner'],
    [ALEX, 'Editor'],
    [BELLA, 'Closed'],
    [CHRIS, 'Editor'],
  ] as const)('the choice of %s is on %s', async (email, name) => {
    await open()
    const g = await choice(email)
    expect(within(g).getAllByRole('radio')).toHaveLength(3)
    expect(radio(g, name)).toBeChecked()
    expect(checked(g)).toHaveLength(1)
  })

  it('a waiting person has nothing chosen', async () => {
    await open()
    const g = await choice(KATE)
    for (const name of ['Owner', 'Editor', 'Closed'] as const) expect(radio(g, name)).not.toBeChecked()
  })

  it('the only listed owner cannot change the role, also with an owner who is not listed', async () => {
    server.people = [person(SAM, 'owner', { you: true }), person(CHRIS, 'owner', { listed: false })]
    const user = await open()
    const g = await choice(SAM)
    expect(within(await row(SAM)).queryByText(ONLY_OWNER)).not.toBeNull()
    for (const name of ['Owner', 'Editor', 'Closed'] as const) expect(radio(g, name)).toBeDisabled()
    await user.click(radio(g, 'Editor'))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(server.puts()).toEqual([])
  })

  it('two owners: both rows say what an owner can, both can be changed', async () => {
    server.people = [person(SAM, 'owner', { you: true }), person(ALEX, 'owner')]
    await open()
    for (const email of [SAM, ALEX]) {
      expect(within(await row(email)).queryByText('Sees and changes everything, and this page')).not.toBeNull()
      for (const name of ['Owner', 'Editor', 'Closed'] as const) expect(radio(await choice(email), name)).toBeEnabled()
    }
    expect(screen.queryByText(ONLY_OWNER)).toBeNull()
  })
})

describe('PeopleScreen: saving', () => {
  it.each([
    ['a waiting person gets Editor', KATE, 'Editor', 'editor'],
    ['a waiting person gets Owner', KATE, 'Owner', 'owner'],
    ['an editor gets Owner', ALEX, 'Owner', 'owner'],
    ['a closed person is opened again', BELLA, 'Editor', 'editor'],
  ] as const)('%s at once, without a question', async (_what, email, name, role) => {
    const user = await open()
    await user.click(radio(await choice(email), name))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(server.puts()).toEqual([{ method: 'PUT', url: '/api/people/' + encodeURIComponent(email), body: { role } }])
    expect(radio(await choice(email), name)).toBeChecked()
  })

  it('another owner is made an editor at once', async () => {
    server.people = [person(SAM, 'owner', { you: true }), person(ALEX, 'owner')]
    const user = await open()
    await user.click(radio(await choice(ALEX), 'Editor'))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(server.puts().map((p) => p.body)).toEqual([{ role: 'editor' }])
  })

  it('after a save the people and meta are loaded again', async () => {
    const user = await open()
    const g = await choice(ALEX)
    await settle()
    const people = server.gets('/api/people')
    const meta = server.gets('/api/meta')
    await user.click(radio(g, 'Owner'))
    await settle()
    expect(server.gets('/api/people'), 'people').toBeGreaterThan(people)
    expect(server.gets('/api/meta'), 'meta').toBeGreaterThan(meta)
  })
})

describe('PeopleScreen: the questions', () => {
  const closeOther = ["won't see any data any more.", 'You can choose a role here again later.']

  it.each([
    ['an editor', ALEX],
    ['a waiting person', KATE],
    ['a person who is not listed', CHRIS],
  ])('closing %s asks first; Cancel sends nothing', async (_who, email) => {
    const user = await open()
    const g = await choice(email)
    const before = checked(g)
    await user.click(radio(g, 'Closed'))
    const d = await dialog('Close access?')
    expect(d).toHaveTextContent(email + ' ' + closeOther[0])
    expect(d).toHaveTextContent(closeOther[1] as string)
    expect(within(d).queryByRole('button', { name: 'Close access' })).not.toBeNull()
    await user.click(within(d).getByRole('button', { name: 'Cancel' }))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(server.puts()).toEqual([])
    expect(checked(await choice(email))).toEqual(before)
  })

  it('"Close access" closes the person', async () => {
    const user = await open()
    await user.click(radio(await choice(ALEX), 'Closed'))
    await user.click(within(await dialog('Close access?')).getByRole('button', { name: 'Close access' }))
    await settle()
    expect(server.puts()).toEqual([{ method: 'PUT', url: '/api/people/alex%40example.com', body: { role: 'closed' } }])
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(radio(await choice(ALEX), 'Closed')).toBeChecked()
  })

  const twoOwners = () => {
    server.people = [person(SAM, 'owner', { you: true }), person(ALEX, 'owner')]
  }

  it.each([
    ['Editor', 'Stop being an owner?', "You won't see this page any more.", 'Make me an editor'],
    ['Closed', 'Close access?', "You won't see any data any more.", 'Close access'],
  ] as const)('the own row to %s asks "%s"; Cancel sends nothing', async (name, title, line, ok) => {
    twoOwners()
    const user = await open()
    await user.click(radio(await choice(SAM), name))
    const d = await dialog(title)
    expect(d).toHaveTextContent(line)
    expect(d).toHaveTextContent('Another owner can give you the role back.')
    expect(within(d).queryByRole('button', { name: ok })).not.toBeNull()
    await user.click(within(d).getByRole('button', { name: 'Cancel' }))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(server.puts()).toEqual([])
    expect(radio(await choice(SAM), 'Owner')).toBeChecked()
  })

  it('"Make me an editor" saves, and the page is This cycle', async () => {
    twoOwners()
    const user = await open()
    await user.click(radio(await choice(SAM), 'Editor'))
    await user.click(within(await dialog('Stop being an owner?')).getByRole('button', { name: 'Make me an editor' }))
    await shown(() => screen.queryByRole('heading', { name: /cycle$/ }), 'This cycle')
    expect(server.puts().map((p) => p.body)).toEqual([{ role: 'editor' }])
    expect(screen.queryByRole('heading', { name: 'People' })).toBeNull()
  })

  it('"Close access" on the own row saves the closing', async () => {
    twoOwners()
    const user = await open()
    await user.click(radio(await choice(SAM), 'Closed'))
    await user.click(within(await dialog('Close access?')).getByRole('button', { name: 'Close access' }))
    await settle()
    expect(server.puts()).toEqual([{ method: 'PUT', url: '/api/people/sam%40example.com', body: { role: 'closed' } }])
  })
})

describe('PeopleScreen: the keyboard', () => {
  /** No question is open and nothing was sent. */
  const nothingChosen = () => {
    expect(server.puts(), 'requests to change a role').toEqual([])
    expect(screen.queryByRole('dialog')).toBeNull()
  }

  it('arrows only move the focus; Enter chooses', async () => {
    const user = await open()
    const g = await choice(ALEX)
    radio(g, 'Editor').focus()
    await user.keyboard('{ArrowRight}')
    await settle()
    nothingChosen()
    expect(document.activeElement).toBe(radio(g, 'Closed'))
    await user.keyboard('{ArrowLeft}{ArrowLeft}')
    await settle()
    nothingChosen()
    expect(document.activeElement).toBe(radio(g, 'Owner'))
    await user.keyboard('{Enter}')
    await settle()
    expect(server.puts().map((p) => p.body)).toEqual([{ role: 'owner' }])
    expect(radio(await choice(ALEX), 'Owner')).toBeChecked()
  })

  it('a waiting person: ArrowUp and ArrowLeft on the first value send nothing', async () => {
    const user = await open()
    const g = await choice(KATE)
    radio(g, 'Owner').focus()
    await user.keyboard('{ArrowUp}{ArrowLeft}')
    await settle()
    nothingChosen()
    expect(document.activeElement).toBe(radio(g, 'Owner'))
  })

  it('a waiting person: ArrowRight twice reaches Closed and sends nothing; Enter there asks to close', async () => {
    const user = await open()
    const g = await choice(KATE)
    radio(g, 'Owner').focus()
    await user.keyboard('{ArrowRight}{ArrowRight}')
    await settle()
    nothingChosen()
    expect(document.activeElement).toBe(radio(g, 'Closed'))
    await user.keyboard('{Enter}')
    await dialog('Close access?')
    expect(server.puts()).toEqual([])
  })

  it('a waiting person: Space on Editor sends editor', async () => {
    const user = await open()
    const g = await choice(KATE)
    radio(g, 'Owner').focus()
    await user.keyboard('{ArrowRight}')
    await settle()
    nothingChosen()
    expect(document.activeElement).toBe(radio(g, 'Editor'))
    await user.keyboard(' ')
    await settle()
    expect(server.puts().map((p) => p.body)).toEqual([{ role: 'editor' }])
  })
})

/** An answer that waits until the test lets it go. */
function hold() {
  let release: () => void = () => undefined
  const gate = new Promise<void>((done) => (release = done))
  return { gate, release: () => release() }
}

const setServerRole = (email: string, role: 'owner' | 'editor' | 'closed') => {
  server.people = server.people.map((p) => (p.email === email ? { ...p, role } : p))
}

describe('PeopleScreen: while a save runs', () => {
  const OTHERS = [KATE, ALEX, BELLA, CHRIS]
  const ariaDisabled = (radios: HTMLElement[]) => radios.map((r) => r.getAttribute('aria-disabled'))
  const expectAllOff = () => {
    const radios = screen.getAllByRole('radio')
    expect(radios).toHaveLength(15)
    expect(ariaDisabled(radios)).toEqual(radios.map(() => 'true'))
  }
  const expectOthersOn = async () => {
    for (const email of OTHERS) {
      const radios = within(await choice(email)).getAllByRole('radio')
      for (const r of radios) {
        expect(r).not.toHaveAttribute('aria-disabled', 'true')
        expect(r).toBeEnabled()
      }
    }
  }

  /** Alex is made an owner with the keyboard; the request named by `held` waits. */
  async function saving(held: 'the save' | 'the reload', afterwards?: () => Response) {
    const user = await open()
    const g = await choice(ALEX)
    await settle()
    const { gate, release } = hold()
    server.override = (method, path) => {
      if (held === 'the save' && method === 'PUT') {
        return gate.then(() => {
          setServerRole(ALEX, 'owner')
          return json(server.people.find((p) => p.email === ALEX))
        })
      }
      if (held === 'the reload' && method === 'GET' && path === '/api/people') {
        return gate.then(() => afterwards?.() ?? json(server.people))
      }
      return undefined
    }
    const pressed = radio(g, 'Owner')
    pressed.focus()
    await user.keyboard('{Enter}')
    await settle()
    const done = async () => {
      server.override = () => undefined
      release()
      await settle()
    }
    return { user, pressed, done }
  }

  it.each(['the save', 'the reload'] as const)(
    'while %s runs every choice is aria-disabled and ignored, and the focus stays',
    async (held) => {
      const { user, pressed, done } = await saving(held)
      expectAllOff()
      expect(document.activeElement).toBe(pressed)
      await user.click(radio(await choice(BELLA), 'Editor'))
      await user.click(radio(await choice(KATE), 'Closed'))
      await settle()
      expect(screen.queryByRole('dialog')).toBeNull()
      expect(server.puts()).toHaveLength(1)
      await done()
      await expectOthersOn()
      await user.click(radio(await choice(BELLA), 'Editor'))
      await settle()
      expect(server.puts()).toHaveLength(2)
    },
  )

  it('after a reload that failed the choices work again', async () => {
    // 404: an answer that isn't asked again
    const { user, done } = await saving('the reload', () => json({ detail: 'boom' }, 404))
    expectAllOff()
    await done()
    const retry = screen.queryByRole('button', { name: 'Retry' })
    if (retry) await user.click(retry)
    await expectOthersOn()
    await user.click(radio(await choice(BELLA), 'Editor'))
    await settle()
    expect(server.puts()).toHaveLength(2)
  })
})

describe('PeopleScreen: the focus after a save', () => {
  it('a waiting person who gets Editor: the focus is on their checked value', async () => {
    const user = await open()
    await user.click(radio(await choice(KATE), 'Editor'))
    await settle()
    const now = radio(await choice(KATE), 'Editor')
    expect(now).toBeChecked()
    expect(document.activeElement).toBe(now)
  })

  it('an editor closed through the dialog: the focus is on their checked value', async () => {
    const user = await open()
    await user.click(radio(await choice(ALEX), 'Closed'))
    await user.click(within(await dialog('Close access?')).getByRole('button', { name: 'Close access' }))
    await settle()
    const now = radio(await choice(ALEX), 'Closed')
    expect(now).toBeChecked()
    expect(document.activeElement).toBe(now)
  })

  it('an applied save with a lost answer moves the person: the focus stays on their choice', async () => {
    server.override = (method) => {
      if (method !== 'PUT') return undefined
      setServerRole(KATE, 'editor')
      return Promise.reject(new TypeError('Failed to fetch'))
    }
    const user = await open()
    await user.click(radio(await choice(KATE), 'Editor'))
    await settle()
    const g = await choice(KATE)
    expect(radio(g, 'Editor')).toBeChecked()
    expect(g).toContainElement(document.activeElement as HTMLElement)
  })

  it('a refused closing: the focus stays on the choice of that person', async () => {
    server.override = (method) => (method === 'PUT' ? json({ detail: 'boom' }, 500) : undefined)
    const user = await open()
    await user.click(radio(await choice(ALEX), 'Closed'))
    await user.click(within(await dialog('Close access?')).getByRole('button', { name: 'Close access' }))
    await settle()
    expect(await choice(ALEX)).toContainElement(document.activeElement as HTMLElement)
  })
})

describe('PeopleScreen: the only owner', () => {
  it('the choice is described by the line under the address', async () => {
    await open()
    expect(await choice(SAM)).toHaveAccessibleDescription(ONLY_OWNER)
  })
})

describe('PeopleScreen: a refused change', () => {
  const answered = (status: number, detail: string) => () => json({ detail }, status)
  const lost = () => Promise.reject(new TypeError('Failed to fetch'))

  it.each([
    ['409', answered(409, 'at least one owner must stay'), 'closed', 'Closed', 'Not saved. At least one owner must stay.'],
    ['404', answered(404, 'no such person'), 'closed', 'Closed', 'Not saved. Try again.'],
    ['500', answered(500, 'boom'), 'closed', 'Closed', 'Not saved. Try again.'],
    ['503', answered(503, 'store unavailable'), 'closed', 'Closed', 'Not saved. Try again.'],
    ['a lost answer after the save was applied', lost, 'owner', 'Owner', 'Not saved. Try again.'],
  ] as const)('%s: the toast says so and the choice is the server\'s again', async (_what, answer, now, name, message) => {
    server.override = (method) => {
      if (method !== 'PUT') return undefined
      setServerRole(ALEX, now)
      return answer()
    }
    const user = await open()
    await user.click(radio(await choice(ALEX), 'Owner'))
    await text(message)
    expect(screen.getByRole('status')).toHaveTextContent(message)
    await settle()
    expect(radio(await choice(ALEX), name)).toBeChecked()
    expect(radio(await choice(ALEX), 'Editor')).not.toBeChecked()
  })

  it('409 and only one owner is left: the line says so', async () => {
    server.people = [person(SAM, 'owner', { you: true }), person(ALEX, 'owner')]
    server.override = (method) => {
      if (method !== 'PUT') return undefined
      setServerRole(ALEX, 'editor')
      return json({ detail: 'at least one owner must stay' }, 409)
    }
    const user = await open()
    await user.click(radio(await choice(SAM), 'Editor'))
    await user.click(within(await dialog('Stop being an owner?')).getByRole('button', { name: 'Make me an editor' }))
    await text('Not saved. At least one owner must stay.')
    await settle()
    expect(within(await row(SAM)).queryByText(ONLY_OWNER)).not.toBeNull()
  })

  it('403 on the save: meta is loaded again, and a person who is no owner any more is on This cycle', async () => {
    server.override = (method) => {
      if (method !== 'PUT') return undefined
      server.me = { ...EDITOR_ME, email: SAM }
      return json({ detail: 'only an owner can do this' }, 403)
    }
    const user = await open()
    await user.click(radio(await choice(ALEX), 'Owner'))
    await shown(() => screen.queryByRole('heading', { name: /cycle$/ }), 'This cycle')
    expect(screen.queryByRole('heading', { name: 'People' })).toBeNull()
  })

  it('403 on the list: meta is loaded again, and the page is This cycle', async () => {
    server.override = (_method, path) => {
      if (path !== '/api/people') return undefined
      server.me = { ...EDITOR_ME, email: SAM }
      return json({ detail: 'only an owner can do this' }, 403)
    }
    await open()
    await shown(() => screen.queryByRole('heading', { name: /cycle$/ }), 'This cycle')
    expect(server.gets('/api/meta')).toBeGreaterThan(1)
  })
})
