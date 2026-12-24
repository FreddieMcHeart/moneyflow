import { useSyncExternalStore } from 'react'

export type SignInState =
  | { kind: 'ok' }
  | { kind: 'ended'; lost: boolean; waiting: boolean }
  | { kind: 'no-access' }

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

export function reportRefusal(status: number, detail: string, method: string): void {
  if (status === 401) {
    if (state.kind === 'no-access') return
    const ended = state.kind === 'ended' ? state : null
    set({ kind: 'ended', lost: method !== 'GET' || (ended?.lost ?? false), waiting: ended?.waiting ?? false })
  } else if (status === 403 && detail === 'no access') {
    set({ kind: 'no-access' })
  }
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
async function askMeta(): Promise<'signed-in' | 'no-access' | 'not-yet'> {
  try {
    const res = await fetch('/api/meta', { headers: { 'x-requested-with': 'XMLHttpRequest' } })
    if (res.status === 200) return 'signed-in'
    if (res.status === 403 && ((await res.json()) as { detail?: unknown }).detail === 'no access') return 'no-access'
  } catch {
    // no network, or a body that is not JSON
  }
  return 'not-yet'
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
    if (answer === 'signed-in') {
      stopRound()
      opened.close()
      set({ kind: 'ok' })
      onSignedIn()
    } else if (answer === 'no-access') {
      stopRound()
      set({ kind: 'no-access' })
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

export function resetSignIn(): void {
  stopRound()
  tab = null
  set({ kind: 'ok' })
}
