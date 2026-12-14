import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-29/T6 mobile regressions (red). jsdom does not apply stylesheets, so the CSS text is read from disk (cwd web/).
// 1. Months at 390px: the fixed table layout + % column widths squeeze every column into the phone width. At max-width 639px the
//    Months tables must use table-layout auto with a min-width so the wrap scrolls. 540px = natural (auto) width of the widest
//    Months table (History 536px, Overview 463px) measured at 1440 in the mock app, rounded up.
// 2. Categories light: .sub-empty uses --ink-3 (AA, 5.62:1 light / 5.97:1 dark on --bg, computed from tokens.css), not --j-dim (2.83:1 light).
const appCss: string = readFileSync('src/styles/app.css', 'utf8');
const norm = (s: string): string => s.replace(/\s+/g, ' ').trim();
const stripComments = (s: string): string => s.replace(/\/\*[\s\S]*?\*\//g, ' ');

type Rule = { media: string | null; selector: string; decls: Map<string, string> };

function parseRules(css: string): Rule[] {
  const src = stripComments(css);
  const rules: Rule[] = [];
  let media: string | null = null;
  let buf = '';
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if (ch === '{') {
      const head = norm(buf);
      buf = '';
      if (head.startsWith('@media')) {
        media = head;
        i++;
        continue;
      }
      const end = src.indexOf('}', i);
      const decls = new Map<string, string>();
      for (const d of src.slice(i + 1, end).split(';')) {
        const k = d.indexOf(':');
        if (k > 0) decls.set(d.slice(0, k).trim(), norm(d.slice(k + 1)));
      }
      if (!head.startsWith('@')) for (const sel of head.split(',')) rules.push({ media, selector: norm(sel), decls });
      i = end + 1;
      continue;
    }
    if (ch === '}') {
      media = null;
      buf = '';
      i++;
      continue;
    }
    buf += ch;
    i++;
  }
  return rules;
}

const rules = parseRules(appCss);
const MOBILE = '@media (max-width: 639px)';

// Declarations that apply to the table of a Months panel inside the mobile block (later rule wins).
function mobileTableDecls(label: 'months-overview' | 'months-history'): Map<string, string> {
  const out = new Map<string, string>();
  for (const r of rules) {
    if (r.media !== MOBILE) continue;
    const s = r.selector;
    const hitsPanel = s.includes('"' + label + '"') || s.includes('"months-"');
    const hitsTable = /\.data-table$/.test(s);
    if (hitsPanel && hitsTable) for (const [k, v] of r.decls) out.set(k, v);
  }
  return out;
}

describe('MF-29/T6 mobile: Months tables scroll instead of squeezing (max-width 639px)', () => {
  for (const label of ['months-overview', 'months-history'] as const) {
    it(label + ' table: table-layout auto in the mobile media block', () => {
      expect(mobileTableDecls(label).get('table-layout')).toBe('auto');
    });
    it(label + ' table: min-width 540px in the mobile media block', () => {
      expect(mobileTableDecls(label).get('min-width')).toBe('540px');
    });
  }
});

describe('MF-29/T6 Categories: .sub-empty muted text meets AA', () => {
  it('.sub-empty color is var(--ink-3)', () => {
    const color = rules.filter((r) => r.selector === '.sub-empty' && r.media === null).map((r) => r.decls.get('color')).filter(Boolean).pop();
    expect(color).toBe('var(--ink-3)');
  });
});
