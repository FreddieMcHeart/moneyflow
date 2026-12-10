import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-28 (spec section 5): jsdom does not apply stylesheets, so the rule text is asserted. Tests run with cwd web/.
const css: string = readFileSync('src/styles/app.css', 'utf8');
const tokens: string = readFileSync('src/styles/tokens.css', 'utf8');

const MARKER = '/* MF-28: Plan category column stays in view */';
const MEDIA = '@media (max-width: 639px)';

type Rule = { selectors: string[]; body: string };

function splitRules(text: string): Rule[] {
  return text
    .split('}')
    .map((chunk) => {
      const i = chunk.lastIndexOf('{');
      if (i < 0) return null;
      const head = chunk.slice(0, i).replace(/\/\*[\s\S]*?\*\//g, '');
      return { selectors: head.split(',').map((s) => s.trim()).filter(Boolean), body: chunk.slice(i + 1) };
    })
    .filter((r): r is Rule => r !== null);
}

// The part of app.css after the marker, split into the balanced phone media block and the rest.
function parts(): { all: Rule[]; phone: Rule[] } {
  const at = css.indexOf(MARKER);
  if (at < 0) return { all: [], phone: [] };
  const block = css.slice(at + MARKER.length);
  const m = block.indexOf(MEDIA);
  if (m < 0) return { all: splitRules(block), phone: [] };
  const open = block.indexOf('{', m);
  let depth = 0;
  let end = block.length;
  for (let i = open; i < block.length; i++) {
    if (block[i] === '{') depth++;
    else if (block[i] === '}') {
      depth--;
      if (depth === 0) { end = i; break; }
    }
  }
  const phoneText = block.slice(open + 1, end);
  const allText = block.slice(0, m) + block.slice(end + 1);
  return { all: splitRules(allText), phone: splitRules(phoneText) };
}

const norm = (s: string) => s.replace(/\s+/g, ' ').trim();

function decls(rules: Rule[], selector: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const r of rules) {
    if (!r.selectors.map(norm).includes(selector)) continue;
    for (const d of r.body.split(';')) {
      const k = d.indexOf(':');
      if (k < 0) continue;
      out.set(norm(d.slice(0, k)), norm(d.slice(k + 1)));
    }
  }
  return out;
}

function expectDecls(rules: Rule[], selector: string, want: [string, string][]) {
  const got = decls(rules, selector);
  expect(got.size, selector + ' has no rule').toBeGreaterThan(0);
  for (const [p, v] of want) expect(got.get(p), selector + ' ' + p).toBe(v);
}

const T = '[aria-labelledby="plan-ahead"] .data-table';
const TH = T + ' th:first-child';
const TD = T + ' td:first-child';
const DARK = '[data-theme="dark"] ';

describe('MF-28 Plan pinned category column', () => {
  it('1. first header and body cells are sticky at every width', () => {
    const { all } = parts();
    for (const sel of [TH, TD]) expectDecls(all, sel, [['position', 'sticky'], ['left', '0'], ['z-index', '1']]);
  });

  it('2. backgrounds: header, body, light editing, dark body, dark editing', () => {
    const { all } = parts();
    expectDecls(all, TH, [['background', 'var(--plan-under)']]);
    expectDecls(all, TD, [['background', 'linear-gradient(var(--row), var(--row)), var(--plan-under)']]);
    expectDecls(all, T + ' tr:has(.plan-editor) td:first-child', [['background', 'linear-gradient(var(--row), var(--row)), var(--row-editing)']]);
    expectDecls(all, DARK + TD, [['background', 'var(--inner-bg)']]);
    expectDecls(all, DARK + T + ' tr:has(.plan-editor) td:first-child', [['background', 'var(--row-editing)']]);
  });

  it('3. the section declares --plan-under: var(--t-plan) (MF-27/T3 row 29)', () => {
    const { all } = parts();
    expectDecls(all, '[aria-labelledby="plan-ahead"]', [['--plan-under', 'var(--t-plan)']]);
  });

  it('4. phone: fixed 164px, wrap, edge shadow; no box-shadow at all widths', () => {
    const { all, phone } = parts();
    for (const sel of [TH, TD]) {
      expectDecls(phone, sel, [
        ['width', '164px'], ['min-width', '164px'], ['max-width', '164px'],
        ['white-space', 'normal'], ['box-shadow', '6px 0 10px -6px var(--shadow-pin)'],
      ]);
    }
    // guard against a vacuous pass: the all-width part must exist
    expect(all.length, 'all-width part is empty (marker missing)').toBeGreaterThan(0);
    for (const r of all) expect(norm(r.body), r.selectors.join(',') + ' has box-shadow').not.toMatch(/box-shadow\s*:/);
  });

  it('5. tokens.css declares --shadow-pin in :root and in dark', () => {
    const rootAt = tokens.indexOf(':root {');
    const darkAt = tokens.indexOf(':root[data-theme="dark"] {');
    const bodyAt = (at: number) => (at < 0 ? '' : tokens.slice(at, tokens.indexOf('}', at)));
    const root = norm(bodyAt(rootAt));
    const dark = norm(bodyAt(darkAt));
    expect(root).toContain('--shadow-pin: rgba(24, 24, 27, 0.12);');
    expect(dark).toContain('--shadow-pin: #0000008c;');
  });
  it('6. the Plan table wrapper is its own stacking context, so pinned cells stay under the fixed tab bar', () => {
    // .tabbar is position: fixed with no z-index; sticky cells with z-index: 1 would paint over it without this
    const d = decls(parts().all, '[aria-labelledby="plan-ahead"] .data-table-wrap');
    expect(d.get('isolation'), '[aria-labelledby="plan-ahead"] .data-table-wrap isolation').toBe('isolate');
  });
});
