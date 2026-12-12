import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-27/T2 (red): the light look of Months and Transactions. jsdom does not apply stylesheets, so the CSS text is read
// from disk. Tests run with cwd web/. Selectors are matched loosely (any rule that applies in light), values exactly.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');
const tokensCss: string = readFileSync('src/styles/tokens.css', 'utf8');

const norm = (s: string): string => s.replace(/\s+/g, ' ').trim();
const stripComments = (s: string): string => s.replace(/\/\*[\s\S]*?\*\//g, ' ');

type Rule = { media: string | null; selector: string; decls: Map<string, string> };

function parseDecls(body: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const d of body.split(';')) {
    const i = d.indexOf(':');
    if (i > 0) out.set(d.slice(0, i).trim(), norm(d.slice(i + 1)));
  }
  return out;
}

// Flat list of style rules in file order; a rule inside an @media block carries its condition text.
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
      const body = src.slice(i + 1, end);
      if (!head.startsWith('@')) {
        for (const sel of head.split(',')) rules.push({ media, selector: norm(sel), decls: parseDecls(body) });
      }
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

const RULES = parseRules(appCss);
const PHONE = /max-width:\s*(?:639(?:\.98)?|640)px/;
const DARK = 'data-theme="dark"';
const LIGHT = 'data-theme="light"';

type Q = { end?: string; has?: RegExp; lightOnly?: boolean; shared?: boolean; phone?: boolean };
// Rules that apply in light: no dark prefix; lightOnly: the selector names [data-theme="light"].
function pick(q: Q): Rule[] {
  return RULES.filter((r) => {
    if (r.selector.includes(DARK)) return false;
    if (q.lightOnly && !r.selector.includes(LIGHT)) return false;
    if (q.shared && r.selector.includes('data-theme=')) return false; // MF-29/T6: the rule names no theme
    if (q.phone === true && !(r.media !== null && PHONE.test(r.media))) return false;
    if (q.phone === false && r.media !== null) return false;
    if (q.end !== undefined && !r.selector.endsWith(q.end)) return false;
    if (q.has !== undefined && !q.has.test(r.selector)) return false;
    return true;
  });
}
// The last declaration of prop among the picked rules, in file order (the cascade winner for equal specificity).
function last(rules: Rule[], ...props: string[]): string | undefined {
  let v: string | undefined;
  for (const r of rules) for (const p of props) if (r.decls.has(p)) v = r.decls.get(p);
  return v;
}

function rootDecls(sel: string): Map<string, string> {
  const css = stripComments(tokensCss);
  const start = css.indexOf(sel + ' {') >= 0 ? css.indexOf(sel + ' {') : css.indexOf(sel + '{');
  const open = css.indexOf('{', start);
  return parseDecls(css.slice(open + 1, css.indexOf('}', open)));
}
const lightTok = rootDecls(':root');
const darkTok = rootDecls(':root[data-theme="dark"]');

const exact = (sel: string, media: 'any' | 'none' = 'none'): Rule[] =>
  RULES.filter((r) => r.selector === sel && (media === 'any' || r.media === null));
const NO_BORDER = /transparent|none|^0/;

describe('MF-27/T2 Months (rows 16, 17, 19)', () => {
  // row 16 (Months stat card light-only rules) deleted in MF-29/T5 D1: the cards are the This cycle StatCard, pinned in mf29T4/mf29T5

  // row 17 (--th-ink tokens, 11.5px/600 light header) replaced in MF-29/T5 V9: one header look in both themes
  it('row 17: the table header is 10.5px / 500 / var(--ink-3) from a rule with no theme (MF-29/T5 V9)', () => {
    const r = RULES.filter((x) => x.media === null && x.selector.endsWith('.data-table th') && !/data-theme=|plan-ahead/.test(x.selector));
    expect(last(r, 'color')).toBe('var(--ink-3)');
    expect(last(r, 'font-size')).toBe('10.5px');
    expect(last(r, 'font-weight')).toBe('500');
  });

  it('row 19: the Closed chip (.months-chip) is var(--chip-bg) / var(--ink-3), Open is var(--ok-bg) / var(--ok), 10.5px / 500, no ::before (MF-29/T5 V12)', () => {
    const r = RULES.filter((x) => x.media === null && x.selector === '.months-chip');
    expect(last(r, 'background')).toBe('var(--chip-bg)');
    expect(last(r, 'color')).toBe('var(--ink-3)');
    expect(last(r, 'font-size')).toBe('10.5px');
    expect(last(r, 'font-weight')).toBe('500');
    const open = RULES.filter((x) => x.media === null && x.selector === '.months-chip.chip-ok');
    expect(last(open, 'background')).toBe('var(--ok-bg)');
    expect(last(open, 'color')).toBe('var(--ok)');
    expect(RULES.filter((x) => /months-chip/.test(x.selector) && /::?before/.test(x.selector)).length).toBe(0);
  });
});

describe('MF-27/T2 Transactions CSS (rows 22-28)', () => {
  it('row 22: .field-label is 12.5px / 500 / var(--ink-2) from a rule that names no theme (MF-29/T6), and has no dark rule', () => {
    const r = pick({ shared: true, has: /\.field-label$/, phone: false });
    expect(last(r, 'font-size')).toBe('12.5px');
    expect(last(r, 'font-weight')).toBe('500');
    expect(last(r, 'color')).toBe('var(--ink-2)');
    expect(RULES.some((x) => x.selector.includes(DARK) && x.selector.includes('.field-label'))).toBe(false);
  });

  it('row 22: the field value (select or input) is right-aligned under 640px from a rule that names no theme (MF-29/T6)', () => {
    expect(last(pick({ shared: true, has: /\.tx-toolbar (select|input)$/, phone: true }), 'text-align')).toBe('right');
  });

  it('row 23: --border-review is #f3e2bc in light (MF-29/T5 V8)', () => {
    expect(lightTok.get('--border-review')).toBe('#f3e2bc');
  });

  it('row 23: --border-review dark is #3a3027 (MF-29/T5 V8)', () => {
    expect(darkTok.get('--border-review') ?? '').toBe('#3a3027');
  });

  it('row 23: the review panel border uses var(--border-review) from a rule with no theme (MF-29/T5 V8)', () => {
    const r = RULES.filter((x) => x.media === null && x.selector === '.panel-review');
    expect(last(r, 'border', 'border-color') ?? '').toContain('var(--border-review)');
  });

  // row 24 (.col-mcc grey cell) deleted in MF-29/T5 V13: the cell holds a span.mcc-chip, which carries the colour (mf29T5.test.tsx)

  it('row 25: the group card title is 15.5px / 600 from a rule that names no theme (MF-29/T6)', () => {
    const r = pick({ shared: true, has: /^\.panel-plain\.card-rows h2$/ });
    expect(last(r, 'font-size')).toBe('15.5px');
    expect(last(r, 'font-weight')).toBe('600');
  });

  it('row 26: the plain-lines table rules are shared, not dark-only (app.css 585-586)', () => {
    const table = exact('.panel-plain.card-rows .data-table');
    const cell = exact('.panel-plain.card-rows .data-table td');
    expect(last(table, 'border-spacing')).toBe('0');
    expect(last(cell, 'background')).toBe('transparent');
    expect(last(cell, 'border-top')).toBe('0');
    expect(last(cell, 'border-left')).toBe('0');
    expect(last(cell, 'border-right')).toBe('0');
    expect(last(cell, 'border-radius')).toBe('0');
    expect(last(cell, 'border-bottom')).toBe('1px solid var(--line)');
  });

  it('row 27: the date cell (.col-date) is var(--ink-quiet) in light', () => {
    expect(last(pick({ has: /\.col-date$/ }), 'color')).toBe('var(--ink-quiet)');
  });

  it('row 28: the count chip (.count-pill) is var(--chip-bg) with no border in light', () => {
    const r = pick({ has: /\.count-pill$/ });
    expect(last(r, 'background')).toBe('var(--chip-bg)');
    expect(last(r, 'border', 'border-color') ?? '').toMatch(NO_BORDER);
  });
});

describe('MF-27/T2 review follow-ups (scope and order)', () => {
  it('row 26: the shared plain-lines td rule comes after the .card-rows td rules it must override (order decides a specificity tie)', () => {
    const idx = (sel: string) => RULES.findIndex((r) => r.selector === sel);
    const plain = idx('.panel-plain.card-rows .data-table td');
    expect(plain).toBeGreaterThan(-1);
    for (const sel of ['.card-rows .data-table td', '.card-rows .data-table td:first-child', '.card-rows .data-table td:last-child']) {
      expect(plain, sel).toBeGreaterThan(idx(sel));
    }
  });

  it('rows 27, 28: the date grey and chip rules are one rule with no theme (MF-29/T6)', () => {
    const shared = RULES.filter((r) => !r.selector.includes('data-theme='));
    expect(shared.some((r) => /col-date$/.test(r.selector) && r.decls.get('color') === 'var(--ink-quiet)')).toBe(true);
    expect(
      shared.some((r) => /\.count-pill$/.test(r.selector) && r.decls.get('background') === 'var(--chip-bg)' && r.decls.get('border') === '0'),
    ).toBe(true);
    expect(RULES.filter((r) => r.selector.includes('data-theme=') && /(col-date|\.count-pill)$/.test(r.selector)).map((r) => r.selector)).toEqual([]);
  });
});
