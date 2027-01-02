import { useSyncExternalStore } from 'react'

export type SignInState =
  | { kind: 'ok' }
  | { kind: 'ended'; lost: boolean; waiting: boolean }
  | { kind: 'no-access' }
  | { kind: 'waiting-role'; email: string }

const REFRESH = '/?gcp-iap-mode=DO_SESSION_REFRESH'
const POLL_MS = 1000
const GIVE_UP_MS = 5 * 60 * 1000

let state: SignInState = { kind: 'ok' }
const listeners = new Set<() => void>()

function set(next: SignInState): void {
  state = next
  listeners.forEach((fn) => fn())
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}

export function useSignIn(): SignInState {
  return useSyncExternalStore(subscribe, () => state)
}

// `waiting` is the address of a person who signs in and has no role yet.
export function reportRefusal(status: number, detail: string, method: string, waiting?: string): void {
  if (status === 401) {
    if (state.kind === 'no-access') return
    const ended = state.kind === 'ended' ? state : null
    set({ kind: 'ended', lost: method !== 'GET' || (ended?.lost ?? false), waiting: ended?.waiting ?? false })
  // eslint-disable-next-line no-restricted-syntax -- a text of the server, compared and never shown
  } else if (status === 403 && detail === 'no access') {
    set(refused(waiting))
  }
}

const refused = (waiting?: string): SignInState => (waiting ? { kind: 'waiting-role', email: waiting } : { kind: 'no-access' })

/** The address in the body of a 403 for a person who waits for a role. */
export function waitingEmail(body: { reason?: unknown; email?: unknown } | undefined): string | undefined {
  return body?.reason === 'waiting' && typeof body.email === 'string' ? body.email : undefined
}

// An answer that arrives for an older round is ignored.
let round = 0
let tab: Window | null = null
let next: ReturnType<typeof setTimeout> | undefined
let deadline: ReturnType<typeof setTimeout> | undefined

function stopRound(): void {
  round += 1
  clearTimeout(next)
  clearTimeout(deadline)
}

function setWaiting(waiting: boolean): void {
  if (state.kind === 'ended') set({ ...state, waiting })
}

// Plain fetch, not api.ts: a 401 here is the expected answer and must not be reported.
// null: an answer that says nothing about the sign-in.
async function askMeta(): Promise<SignInState | null> {
  try {
    const res = await fetch('/api/meta', { headers: { 'x-requested-with': 'XMLHttpRequest' } })
    if (res.status === 200) return { kind: 'ok' }
    if (res.status === 401) return { kind: 'ended', lost: false, waiting: false }
    if (res.status === 403) {
      const body = (await res.json()) as { detail?: unknown; reason?: unknown; email?: unknown }
      // eslint-disable-next-line no-restricted-syntax -- a text of the server, compared and never shown
      if (body.detail === 'no access') return refused(waitingEmail(body))
    }
  } catch {
    // no network, or a body that is not JSON
  }
  return null
}

export function startSignIn(onSignedIn: () => void): void {
  stopRound()
  tab?.close()
  // No "noopener": the handle is needed to see the tab closed and to close it.
  const opened = window.open(REFRESH)
  tab = opened
  if (!opened) {
    location.reload()
    return
  }
  const mine = round
  const poll = async () => {
    const closed = opened.closed // read first: a closed tab still gets one last check
    const answer = await askMeta()
    if (mine !== round) return
    if (answer?.kind === 'ok') {
      stopRound()
      opened.close()
      set(answer)
      onSignedIn()
    } else if (answer && answer.kind !== 'ended') {
      stopRound()
      set(answer)
    } else if (closed) {
      stopRound()
      setWaiting(false)
    } else {
      next = setTimeout(() => void poll(), POLL_MS)
    }
  }
  next = setTimeout(() => void poll(), POLL_MS)
  deadline = setTimeout(() => {
    stopRound()
    setWaiting(false)
  }, GIVE_UP_MS)
  setWaiting(true)
}

/** "Try again" on the waiting page. */
export async function tryAgain(onSignedIn: () => void): Promise<void> {
  const answer = await askMeta()
  if (!answer || state.kind !== 'waiting-role') return
  set(answer)
  if (answer.kind === 'ok') onSignedIn()
}

export function resetSignIn(): void {
  stopRound()
  tab = null
  set({ kind: 'ok' })
}
