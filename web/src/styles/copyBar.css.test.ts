// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

// The sign of a copy: .copy-bar and its parts. Tests run with cwd web/.
const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')

interface Rule {
  media: string
  selector: string
  body: string
}

// splits app.css into rules, keeping the @media condition each one sits in
function parse(text: string, media = ''): Rule[] {
  const out: Rule[] = []
  let depth = 0
  let start = 0
  let open = 0
  for (let i = 0; i < text.length; i++) {
    if (text[i] === ';' && depth === 0) start = i + 1
    else if (text[i] === '{') {
      if (depth++ === 0) open = i
    } else if (text[i] === '}' && --depth === 0) {
      const head = text.slice(start, open).trim()
      const inner = text.slice(open + 1, i)
      if (head.startsWith('@media')) out.push(...parse(inner, head))
      else if (!head.startsWith('@')) for (const s of head.split(',')) out.push({ media, selector: s.trim(), body: inner.trim() })
      start = i + 1
    }
  }
  return out
}
const rules = parse(css)

// the bar's own variables (--copy..., --...bar...) are replaced by their value
const vars = new Map([...css.matchAll(/(--[\w-]+)\s*:\s*([^;{}]+)/g)].map((m) => [m[1] as string, (m[2] as string).trim()]))
const OWN = /var\((--copy[\w-]*|--[\w-]*bar[\w-]*)(?:\s*,[^()]*)?\)/g
const resolve = (v: string): string => v.replace(OWN, (all, name: string) => vars.get(name) ?? all)

const decls = (list: Rule[]): Map<string, string> => {
  const out = new Map<string, string>()
  for (const r of list)
    for (const d of r.body.split(';')) {
      const [prop = '', value] = d.split(/:(.*)/s).map((s) => s.trim())
      if (prop && value !== undefined) out.set(prop, resolve(value))
    }
  return out
}
const of = (selector: string) => decls(rules.filter((r) => !r.media && r.selector === selector))
// rules that reach the element only after the bar (sibling selector, :has, a wrapper class)
const afterBar = (target: RegExp) => decls(rules.filter((r) => !r.media && r.selector.includes('.copy-bar') && target.test(r.selector)))
const PHONE = /max-width:\s*639(?:\.\d+)?px|width\s*<\s*640px/

const bar = () => of('.copy-bar')
const fontSize = /^(?:var\(--fs-body\)|calc\(var\(--fs-body\) \* var\(--fs-scale\)\))$/
// 36px and the top inset, which is 0 in a browser
const less36 = /^calc\(\s*100d?vh\s*-\s*36px\s*-\s*env\(safe-area-inset-top, 0px\)\s*\)$/

describe('MF-53/T3 app.css: the sign of a copy', () => {
  it('is 36px high under the top inset and sticks to the top', () => {
    expect(bar().get('height')).toBe('calc(36px + var(--safe-top))')
    expect(bar().get('position')).toBe('sticky')
    expect(bar().get('top')).toMatch(/^0(?:px)?$/)
  })

  it('has the review background and a 1px bottom line', () => {
    expect(bar().get('background') ?? bar().get('background-color')).toBe('var(--bg-review)')
    const line = bar().get('border-bottom') ?? ''
    expect(line).toContain('1px')
    expect(line).toContain('var(--border-review)')
  })

  it('has side padding 20px, 16px on the phone', () => {
    const sides = (list: Rule[]): string[] => {
      const d = decls(list)
      const short = (d.get('padding') ?? '').split(/\s+/)
      const inline = (d.get('padding-inline') ?? '').split(/\s+/)
      const right = d.get('padding-right') || inline[1] || inline[0] || short[1] || short[0]
      const left = d.get('padding-left') || inline[0] || short[3] || short[1] || short[0]
      return [left ?? '', right ?? '']
    }
    const own = rules.filter((r) => r.selector === '.copy-bar')
    expect(sides(own.filter((r) => !r.media))).toEqual(['20px', '20px'])
    expect(sides(own.filter((r) => PHONE.test(r.media)))).toEqual(['16px', '16px'])
  })

  it('takes the text size and colours from the tokens', () => {
    expect(bar().get('font-size') ?? '').toMatch(fontSize)
    expect(of('.copy-bar-title').get('font-weight')).toBe('600')
    expect(of('.copy-bar-title').get('color')).toBe('var(--j-heading)')
    expect(of('.copy-bar-note').get('color')).toBe('var(--ink-2)')
    expect(of('.copy-bar-link').get('font-weight')).toBe('600')
    expect(of('.copy-bar-link').get('color')).toBe('var(--accent-ink)')
  })

  it('has no raw colour and no raw font size', () => {
    const own = rules.filter((r) => r.selector.includes('.copy-bar'))
    expect(own.length).toBeGreaterThan(0)
    for (const r of own) {
      expect(r.body, r.selector).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|oklch)\(|:\s*(?:white|black|red|yellow|orange)\b/i)
      const size = decls([r]).get('font-size')
      if (size) expect(size, r.selector).toMatch(/var\(--fs-/)
    }
  })

  it('lies above the page and below popovers, dialogs and the sign-in layer', () => {
    const z = Number(bar().get('z-index') ?? NaN)
    expect(z).toBeGreaterThan(1)
    for (const other of ['.popover-panel', '.select-list', '.modal-backdrop', '.toast', '.signin-layer']) {
      expect(z, other).toBeLessThan(Number(of(other).get('z-index') ?? NaN))
    }
  })

  it('moves the sidebar under the bar: top 36px, 36px shorter', () => {
    const side = afterBar(/\.sidebar(?![\w-])/)
    // or the plain .sidebar rule, fed by a variable of the bar
    expect(side.get('top') ?? of('.sidebar').get('top')).toBe('calc(36px + env(safe-area-inset-top, 0px))')
    expect(side.get('height') ?? of('.sidebar').get('height') ?? '').toMatch(less36)
  })

  it('makes .app at least the window minus the bar', () => {
    expect(afterBar(/\.app(?![\w-])/).get('min-height') ?? of('.app').get('min-height') ?? '').toMatch(less36)
  })

  it('keeps a focused element clear of the bar', () => {
    expect(of('html:has(.copy-bar)').get('scroll-padding-top')).toBe('calc(36px + var(--safe-top))')
  })

  it('hides the note under 640px', () => {
    const note = decls(rules.filter((r) => PHONE.test(r.media) && r.selector.endsWith('.copy-bar-note')))
    expect(note.get('display')).toBe('none')
  })
})
