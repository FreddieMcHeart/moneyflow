import { beforeEach, describe, expect, it } from 'vitest'
import { clearWriteToken, getWriteToken, setWriteToken } from './writeToken'

beforeEach(() => localStorage.clear())

describe('writeToken', () => {
  it('returns null when nothing is stored', () => {
    expect(getWriteToken()).toBeNull()
  })

  it('stores the token under the localStorage key mf-write-token and reads it back', () => {
    setWriteToken('tok-abc')
    expect(localStorage.getItem('mf-write-token')).toBe('tok-abc')
    expect(getWriteToken()).toBe('tok-abc')
  })

  it('clearWriteToken removes the key and getWriteToken returns null again', () => {
    setWriteToken('tok-abc')
    clearWriteToken()
    expect(localStorage.getItem('mf-write-token')).toBeNull()
    expect(getWriteToken()).toBeNull()
  })
})
