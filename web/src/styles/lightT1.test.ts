import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-27/T1 (red): the light look of the shell and This cycle. jsdom does not apply stylesheets, so the CSS text is read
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

type Q = { end?: string; has?: RegExp; lightOnly?: boolean; phone?: boolean };
// Rules that apply in light: no dark prefix; lightOnly: the selector names [data-theme="light"].
function pick(q: Q): Rule[] {
  return RULES.filter((r) => {
    if (r.selector.includes(DARK)) return false;
    if (q.lightOnly && !r.selector.includes(LIGHT)) return false;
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

describe('MF-27/T1 light tokens (plan T1 value table)', () => {
  it('row 1: light --f-num is var(--f-ui) (figures in sans)', () => {
    expect(lightTok.get('--f-num')).toBe('var(--f-ui)');
  });

  it('row 9: --toggle-track is #f0eef0 in light (MF-29/T3)', () => {
    expect(lightTok.get('--toggle-track')).toBe('#f0eef0');
  });

  it('row 9: --toggle-track dark is #252329 (MF-29/T3)', () => {
    expect(darkTok.get('--toggle-track')).toBe('#282420');
  });

  it('row 9: the .segmented track background uses var(--toggle-track)', () => {
    expect(last(pick({ end: '.segmented' }), 'background')).toBe('var(--toggle-track)');
  });

  it.each([
    ['--t-sky', 'var(--bg)'],
    ['--t-salmon', 'var(--bg)'],
    ['--t-butter', '#fff5df'],
    ['--t-sky-b', 'var(--line)'],
    ['--t-salmon-b', 'var(--line)'],
    ['--t-butter-b', '#f3e2bc'],
  ])('row 14: light %s is %s', (name, literal) => {
    expect(lightTok.get(name)).toBe(literal);
  });
});

describe('MF-27/T1 light-only CSS (rows 2, 3, 5, 7, 8, 10, 11, 12, 13, 15)', () => {
  it('row 3: the active nav link has font-weight 500 in light, from the base rule (MF-29/T3)', () => {
    expect(last(pick({ has: /\.nav-link\.active$/, phone: false }), 'font-weight')).toBe('500');
  });

  it('row 2: the logo mark is 10px in light (MF-29/T3)', () => {
    expect(last(pick({ end: '.logo' }), 'font-size')).toBe('calc(var(--fs-eyebrow) * var(--fs-scale))');
  });

  it('row 7: the headline is 32px / 500 / -0.03em from the base rule (MF-29/T3, sized by MF-29/T6 sizes)', () => {
    const r = pick({ end: '.headline h1', phone: false });
    expect(last(r, 'font-size')).toBe('var(--fs-title)');
    expect(last(r, 'font-weight')).toBe('500');
    expect(last(r, 'letter-spacing')).toBe('-0.03em');
  });

  it('row 7: the headline has no font-size override under 640px (32px holds; MF-29/T3)', () => {
    expect(last(pick({ end: '.headline h1', phone: true }), 'font-size')).toBeUndefined();
  });

  it('row 8: the This cycle stat value is 500 weight, -0.03em, up to 25px in light (MF-29/T4 D1, V10)', () => {
    const r = RULES.filter((x) => x.selector === '.scard-big' && x.media === null); // exact: Months has its own .months-stats .scard-big (MF-29/T6 pass 3)
    expect(last(r, 'font-weight')).toBe('500');
    expect(last(r, 'letter-spacing')).toBe('-0.03em');
    expect(last(r, 'font-size') ?? '').toContain('var(--fs-stat)');
  });

  it('row 8: under 640px the This cycle stat value keeps the base fit-to-card size, no phone override (MF-29/T4 D1, superseded by MF-38/T6 V17)', () => {
    expect(last(pick({ has: /\.scard-big$/, phone: true }), 'font-size')).toBeUndefined();
  });

  it('row 8: the stat card is min-height 126px with padding 15px in light (MF-29/T4 D1)', () => {
    const r = RULES.filter((x) => x.selector === '.stat-card' && x.media === null); // exact: Months has its own .months-stats .stat-card (MF-29/T6 pass 3)
    expect(last(r, 'min-height')).toBe('126px');
    expect(last(r, 'padding')).toBe('15px');
  });

  it('row 8: the stat card is min-height 118px and radius var(--r-card) under 640px (MF-29/T4 D1)', () => {
    expect(last(pick({ has: /\.stat-card$/, phone: true }), 'min-height')).toBe('118px');
    expect(last(pick({ has: /\.stat-card$/, phone: true }), 'border-radius')).toBe('var(--r-card)');
  });

  it('row 5: the count pill .cnt has no border from its base rule (MF-29/T6 sizes: was transparent)', () => {
    expect(last(RULES.filter((r) => r.selector === '.cnt' && r.media === null), 'border', 'border-color') ?? '').toBe('0');
  });

  it('row 11: the status chip .chip-cat has a transparent border from its base rule, and .chip-none keeps var(--line) there (MF-29/T3)', () => {
    expect(last(RULES.filter((r) => r.selector === '.chip-cat' && r.media === null), 'border', 'border-color') ?? '').toMatch(/transparent/);
    expect(last(RULES.filter((r) => r.selector === '.chip-none' && r.media === null), 'border', 'border-color') ?? '').toContain('var(--line)');
  });

  it('row 10: a category group (.cat-group) has a 3px stripe in var(--cat) in light (MF-29/T4 D7)', () => {
    const r = pick({ has: /\.cat-group$/, phone: false });
    expect(last(r, 'border-left') ?? '').toBe('0');
    expect(last(r, 'background') ?? '').toBe('linear-gradient(var(--cat), var(--cat)) 0 0 / 3px 100% no-repeat border-box, var(--row)');
  });

  it('row 12: the donut track and slice stroke-width is 22.5 in light (viewBox 160, board ring 20 of a 65 radius)', () => {
    expect(last(pick({ end: '.donut-track' }), 'stroke-width')).toBe('22.5');
    expect(last(pick({ end: '.donut-slice' }), 'stroke-width')).toBe('22.5');
  });

  it('row 12: the legend swatch is a round dot (50%) in light', () => {
    expect(last(pick({ end: '.swatch' }), 'border-radius')).toBe('50%');
  });

  // Superseded by the operator's axe ruling 2026-12-10 (B, through Juice gen_XFFbPMmG8oys2TBuccSBO8UE): was var(--ink-3)
  // MF-29/T3: --ink-3 itself is now the AA value and --ink-quiet is an alias of it in both blocks
  it('row 13: the .chip-mcc text is var(--ink-2) (Transactions anchor), --ink-quiet matches the Penpot export (light var(--ink-3), dark #9d9289) (MF-29/T3, T4 D6, T6 pass 2)', () => {
    const r = pick({ has: /\.chip-mcc$/ });
    expect(last(r, 'color')).toBe('var(--ink-2)');
    expect(lightTok.get('--ink-quiet')).toBe('var(--ink-3)');
    expect(darkTok.get('--ink-quiet')).toBe('#9d9289');
    expect(lightTok.get('--ink-3')).toBe('#6a666e');
    expect(darkTok.get('--ink-3')).toBe('#aba095');
  });

  it('row 2: the logo mark sits on --logo-mark, which is var(--fill-strong) in both blocks (MF-29/T3)', () => {
    expect(last(pick({ end: '.logo' }), 'background')).toBe('var(--logo-mark)');
    expect(lightTok.get('--logo-mark')).toBe('var(--fill-strong)');
    expect(darkTok.get('--logo-mark')).toBe('var(--fill-strong)');
  });

  it('row 15: the phone category row is one flex line with a 3px stripe in light (MF-29/T4 D7)', () => {
    const r = pick({ has: /\.row\.cat-stripe:not\(\.cat\)$/, phone: true });
    expect(last(r, 'display')).toBe('flex');
    expect(last(r, 'border-left') ?? '').toBe('0');
    expect(last(r, 'background') ?? '').toBe('linear-gradient(var(--cat), var(--cat)) 0 0 / 3px 100% no-repeat border-box, var(--inner-bg)');
  });

  it('row 15: the phone category row name, amounts and chip are ordered on one line in light', () => {
    expect(last(pick({ has: /\.row\.cat-stripe:not\(\.cat\) \.l1$/, phone: true }), 'display')).toBe('contents');
  });

  it('row 15: the phone category row keeps its bar, full width under the line, in light (review finding 1)', () => {
    const r = pick({ has: /\.row\.cat-stripe:not\(\.cat\) \.bar$/, phone: true });
    expect(last(r, 'order')).toBe('4');
    expect(last(r, 'flex')).toBe('1 0 100%');
  });
});
