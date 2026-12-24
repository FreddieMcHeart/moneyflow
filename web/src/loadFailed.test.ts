import { describe, expect, it } from 'vitest'
import { ApiError, loadFailed } from './api'

const failed = (error: Error | null, data?: unknown) => loadFailed({ isError: error !== null, error, data })

describe('loadFailed: a page shows its error', () => {
  it('no error: no', () => expect(failed(null, {})).toBe(false))
  it('any error before the first data: yes', () => {
    expect(failed(new ApiError(401, 'sign in'))).toBe(true)
    expect(failed(new ApiError(500, 'x'))).toBe(true)
  })
  it('a 401 on a reload: no, the page and its open form stay', () => expect(failed(new ApiError(401, 'sign in'), {})).toBe(false))
  it.each([403, 404, 500, 503])('a %i on a reload: yes, old figures are not shown as new', (s) => {
    expect(failed(new ApiError(s, 'x'), {})).toBe(true)
  })
  it('no network on a reload: yes', () => expect(failed(new TypeError('Failed to fetch'), {})).toBe(true))
})
