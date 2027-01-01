import { act, render, screen, waitFor, within } from '@testing-library/react'
import { createElement } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { expect, vi } from 'vitest'
import App from '../App'
import type { Person } from '../api'
import accounts from '../mocks/accounts.json'
import cashEdits from '../mocks/cash-edits.json'
import categories from '../mocks/categories.json'
import cycle from '../mocks/cycle.json'
import meta from '../mocks/meta.json'
import transactions from '../mocks/transactions.json'
import transfers from '../mocks/transfers.json'
import { NO_BANK } from './bankLoad'

export const KATE = 'kate@example.com'
export const SAM = 'sam@example.com'
export const ALEX = 'alex@example.com'
export const BELLA = 'bella@example.com'
export const CHRIS = 'chris@example.com'

export const person = (email: string, role: Person['role'], more: Partial<Person> = {}): Person => ({ email, role, listed: true, you: false, ...more })

/** The five of the board. */
export const board = (): Person[] => [
  person(KATE, 'waiting'),
  person(SAM, 'owner', { you: true }),
  person(ALEX, 'editor'),
  person(BELLA, 'closed'),
  person(CHRIS, 'editor', { listed: false }),
]

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

type Me = { email: string; role: string; people: boolean }
export const OWNER_ME: Me = { email: SAM, role: 'owner', people: true }
export const EDITOR_ME: Me = { email: ALEX, role: 'editor', people: false }

export function fakeServer() {
  const server = {
    me: OWNER_ME as Me,
    people: board(),
    history: [] as unknown[],
    asked: [] as { method: string; url: string; body: unknown }[],
    /** Answers a request instead of the data, when it gives a response. */
    override: (() => undefined) as (method: string, path: string) => Response | Promise<Response> | undefined,
    puts: () => server.asked.filter((a) => a.method === 'PUT'),
    gets: (url: string) => server.asked.filter((a) => a.method === 'GET' && a.url === url).length,
    fetch: async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
      server.asked.push({ method, url, body })
      const path = url.split('?')[0] as string
      const answer = server.override(method, path)
      if (answer) return answer
      if (method === 'PUT' && path.startsWith('/api/people/')) {
        const email = decodeURIComponent(path.slice('/api/people/'.length))
        const role = (body as { role: Person['role'] }).role
        server.people = server.people.map((p) => (p.email === email ? { ...p, role } : p))
        if (email === server.me.email) server.me = { email, role, people: role === 'owner' }
        return json(server.people.find((p) => p.email === email))
      }
      if (path === '/api/people') return json(server.people)
      if (path === '/api/meta') return json({ ...meta, me: server.me })
      if (path.endsWith('/history')) return json(server.history)
      const data: Record<string, unknown> = {
        '/api/accounts': accounts,
        '/api/bank-load': NO_BANK,
        '/api/cash-edits': cashEdits,
        '/api/categories': categories,
        '/api/cycle': cycle,
        '/api/transactions': transactions,
        '/api/transfers': transfers,
      }
      return path in data ? json(data[path]) : json({ detail: 'not found' }, 404)
    },
  }
  return server
}

export function stubBrowser(fetch: unknown): void {
  vi.stubGlobal('fetch', fetch)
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
}

export const renderApp = (path: string) => render(createElement(MemoryRouter, { initialEntries: [path] }, createElement(App)))

/** Lets the answers that are on their way arrive. */
export const settle = () => act(() => new Promise<void>((done) => setTimeout(done, 50)))

export async function shown<T extends HTMLElement>(find: () => T | null, what: string): Promise<T> {
  await waitFor(() => expect(find(), what).not.toBeNull())
  return find() as T
}

export const choice = (email: string) => shown(() => screen.queryByRole('radiogroup', { name: email }), 'radiogroup "' + email + '"')

export const radio = (group: HTMLElement, name: 'Owner' | 'Editor' | 'Closed') => within(group).getByRole('radio', { name })

/** The smallest element around the choice that also shows the address. */
export async function row(email: string): Promise<HTMLElement> {
  let el: HTMLElement = await choice(email)
  while (!(el.textContent ?? '').includes(email) && el.parentElement) el = el.parentElement
  return el
}
