import { afterEach, describe, expect, it, vi } from 'vitest'
import { forgetOldToken } from './oldToken'

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('forgetOldToken', () => {
  it('removes the mf-write-token key', () => {
    localStorage.setItem('mf-write-token', 'mock-value')
    forgetOldToken()
    expect(localStorage.getItem('mf-write-token')).toBeNull()
  })

  it('removes only that key', () => {
    localStorage.setItem('mf-write-token', 'mock-value')
    localStorage.setItem('mf-theme', 'dark')
    forgetOldToken()
    expect(localStorage.getItem('mf-write-token')).toBeNull()
    expect(localStorage.getItem('mf-theme')).toBe('dark')
  })

  it('does not throw when localStorage throws', () => {
    const boom = vi.fn(() => {
      throw new Error('storage blocked')
    })
    vi.stubGlobal('localStorage', { getItem: boom, setItem: boom, removeItem: boom, clear: () => undefined })
    expect(() => forgetOldToken()).not.toThrow()
    expect(boom).toHaveBeenCalledWith('mf-write-token')
  })
})
