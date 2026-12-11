import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-29/T5 (red): Months and Transactions against their anchors (t5-design.md decisions 2, 3, 4, 5, 8, CSS and tokens). jsdom does not apply stylesheets, so the CSS text is read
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

const canon = (s: string | undefined): string | undefined => s?.toLowerCase().replace(/\s+/g, '').replace(/(^|[^0-9])0\./g, '$1.');
const exact = (sel: string, media: 'none' | 'phone' = 'none'): Rule[] =>
  RULES.filter((r) => r.selector === sel && (media === 'none' ? r.media === null : r.media !== null && PHONE.test(r.media)));
const themed = (re: RegExp): string[] => RULES.filter((r) => /data-theme=/.test(r.selector) && re.test(r.selector)).map((r) => r.selector);


const lines = appCss.split('\n');

const PLAN_OR_EDGE = /plan-ahead|data-open-month|nth-child\(n/;
const noTheme = (r: Rule): boolean => !/data-theme=/.test(r.selector);

describe('MF-29/T5 V9: table headers (decision 2)', () => {
  // every th rule outside the Plan screen (T6 owns plan-ahead), outside the phone layout
  const thRules = RULES.filter((r) => r.media === null && /(^|\s)th$/.test(r.selector) && /data-table/.test(r.selector) && !PLAN_OR_EDGE.test(r.selector));
  const base = thRules.filter(noTheme);

  it('th is 10.5px from rules that name no theme', () => {
    expect(last(base, 'font-size')).toBe('10.5px');
  });
  it('th is weight 500', () => {
    expect(last(base, 'font-weight')).toBe('500');
  });
  it('th colour is var(--ink-3)', () => {
    expect(last(base, 'color')).toBe('var(--ink-3)');
  });
  it('th is text-transform none with letter-spacing 0.01em', () => {
    expect(last(base, 'text-transform')).toBe('none');
    expect(canon(last(base, 'letter-spacing'))).toBe(canon('0.01em'));
  });
  it('no [data-theme] rule restyles a table header outside Plan (the dark uppercase override and the light 11.5px/--th-ink rules are gone)', () => {
    expect(thRules.filter((r) => !noTheme(r)).map((r) => r.selector)).toEqual([]);
  });
  it('--th-ink is deleted from both token blocks and from app.css', () => {
    expect({ light: lightTok.has('--th-ink'), dark: darkTok.has('--th-ink'), css: appCss.includes('--th-ink') }).toEqual({ light: false, dark: false, css: false });
  });
});

describe('MF-29/T5 V11: Months Overview Plan column (decision 3)', () => {
  const planCol = (r: Rule): boolean => /months-overview/.test(r.selector) && /nth-child\(3\)|col-plan/.test(r.selector) && !/\bth\b/.test(r.selector);
  it('the Plan cells are var(--ink-3) from a rule that names no theme', () => {
    const hit = RULES.filter((r) => planCol(r) && noTheme(r));
    expect(last(hit, 'color')).toBe('var(--ink-3)');
  });
  it('no [data-theme] rule colours the Plan column (the dark orange rule is gone)', () => {
    expect(RULES.filter((r) => planCol(r) && !noTheme(r)).map((r) => r.selector)).toEqual([]);
  });
});

describe('MF-29/T5 V12: Open/Closed chips (decision 4)', () => {
  const chipRules = RULES.filter((r) => r.media === null && r.selector === '.months-chip');
  const okRules = RULES.filter((r) => r.media === null && r.selector === '.months-chip.chip-ok');

  it('no months-chip rule has a ::before (no dot in either theme)', () => {
    expect(RULES.filter((r) => /months-chip/.test(r.selector) && /::?before/.test(r.selector)).map((r) => r.selector)).toEqual([]);
  });
  it('no months-chip rule names a theme', () => {
    expect(themed(/months-chip/)).toEqual([]);
  });
  it('Closed: background var(--chip-bg), colour var(--ink-3)', () => {
    expect(last(chipRules, 'background')).toBe('var(--chip-bg)');
    expect(last(chipRules, 'color')).toBe('var(--ink-3)');
  });
  it('Open: background var(--ok-bg), colour var(--ok)', () => {
    expect(last(okRules, 'background')).toBe('var(--ok-bg)');
    expect(last(okRules, 'color')).toBe('var(--ok)');
  });
  it('both chips are 10.5px / 500, padding 2.5px 9px, pill radius (from .months-chip or .chip)', () => {
    const all = RULES.filter((r) => r.media === null && (r.selector === '.months-chip' || r.selector === '.chip'));
    expect(last(all, 'font-size')).toBe('10.5px');
    expect(last(all, 'font-weight')).toBe('500');
    expect(last(chipRules, 'padding')).toBe('2.5px 9px');
    expect(last(all, 'border-radius')).toBe('var(--r-pill)');
  });
});

describe('MF-29/T5 V8: To review panel (decision 5)', () => {
  it.each([
    ['--bg-review', '#fff5df', '#241f1c'],
    ['--border-review', '#f3e2bc', '#3a3027'],
  ])('%s is %s in light and %s in dark', (name, light, dark) => {
    expect({ light: canon(lightTok.get(name)), dark: canon(darkTok.get(name)) }).toEqual({ light: canon(light), dark: canon(dark) });
  });
  it('.panel-review takes var(--bg-review) and var(--border-review) from one rule', () => {
    const r = RULES.filter((x) => x.media === null && x.selector === '.panel-review' && noTheme(x));
    expect(last(r, 'background', 'background-color')).toBe('var(--bg-review)');
    expect(last(r, 'border-color')).toBe('var(--border-review)');
  });
  it('no [data-theme] rule sets the panel-review box (the dark brown/orange override is gone)', () => {
    expect(RULES.filter((r) => /data-theme=/.test(r.selector) && /\.panel-review$/.test(r.selector)).map((r) => r.selector)).toEqual([]);
  });
});

describe('MF-29/T5 rule 8: no new theme overrides', () => {
  it('app.css [data-theme] lines do not rise above 23 dark / 14 light', () => {
    const dark = lines.filter((l) => l.includes('[data-theme="dark"]')).length;
    const light = lines.filter((l) => l.includes('[data-theme="light"]')).length;
    expect({ dark: dark <= 23, light: light <= 14, counts: { dark, light } }).toEqual({ dark: true, light: true, counts: { dark, light } });
  });
});
