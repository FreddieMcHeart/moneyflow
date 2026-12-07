const KEY = 'mf-write-token'

export function getWriteToken(): string | null {
  return localStorage.getItem(KEY)
}

export function setWriteToken(t: string): void {
  localStorage.setItem(KEY, t)
}

export function clearWriteToken(): void {
  localStorage.removeItem(KEY)
}
