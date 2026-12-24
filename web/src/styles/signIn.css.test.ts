// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

// The sign-in dialog: .signin-layer (the fixed scrim) and .signin-dialog (the box). Tests run with cwd web/.
const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
  selectors: (m[1] as string).split(',').map((s) => s.trim()),
  body: (m[2] as string).trim(),
}))
const bodyOf = (selector: string): string => rules.filter((r) => r.selectors.includes(selector)).map((r) => r.body).join(';')
const zOf = (selector: string): number => Number(/(?:^|;)\s*z-index:\s*(\d+)/.exec(bodyOf(selector))?.[1] ?? NaN)
const signInRules = () => rules.filter((r) => r.selectors.some((s) => s.includes('.signin')))

describe('app.css: the sign-in dialog', () => {
  it('is 400px wide', () => {
    expect(bodyOf('.signin-dialog')).toMatch(/(?:^|;)\s*width:\s*(?:400px|min\(400px,[^;]+\))/)
  })

  it.each(['.modal-backdrop', '.popover-panel', '.color-popover', '.select-list', '.toast'])('its layer is above %s', (other) => {
    expect(zOf(other)).toBeGreaterThan(0)
    expect(zOf('.signin-layer')).toBeGreaterThan(zOf(other))
  })

  it('the layer covers the window with the page colour at 0.72', () => {
    const body = bodyOf('.signin-layer')
    expect(body).toMatch(/position:\s*fixed/)
    expect(body).toMatch(/inset:\s*0/)
    expect(body).toMatch(/color-mix\([^;]*var\(--page\)\s+72%[^;]*transparent/)
  })

  it('every colour, radius and size is a token', () => {
    expect(signInRules().length).toBeGreaterThan(0)
    for (const { selectors, body } of signInRules()) {
      const at = selectors.join(', ')
      expect(body, at).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|oklch)\(/i)
      for (const decl of body.split(';')) {
        const [prop = '', value = ''] = decl.split(/:(.*)/s).map((s) => s.trim())
        if (/radius|^gap$|^padding|^margin|^font-size/.test(prop) && !/^(?:0|auto)$/.test(value)) expect(value, at + ' ' + prop).toMatch(/var\(--/)
        if (/radius|^gap$|^padding|^margin|^font-size/.test(prop)) expect(value, at + ' ' + prop).not.toMatch(/\d(?:px|rem|em)\b/)
      }
    }
  })
})
