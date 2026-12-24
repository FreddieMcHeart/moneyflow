export function forgetOldToken(): void {
  try {
    localStorage.removeItem('mf-write-token')
  } catch {
    // a blocked storage holds no old value to remove
  }
}
