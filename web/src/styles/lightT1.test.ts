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

  it('row 9: --toggle-track is #f6f6f3 in light', () => {
    expect(lightTok.get('--toggle-track')).toBe('#f6f6f3');
  });

  it('row 9: --toggle-track has a dark declaration equal to what dark renders today (#1b1919)', () => {
    expect(darkTok.get('--toggle-track')).toBe('#1b1919');
  });

  it('row 9: the .toggle track background uses var(--toggle-track)', () => {
    expect(last(pick({ end: '.toggle' }), 'background')).toBe('var(--toggle-track)');
  });

  it.each([
    ['--t-sky', '#f4f7fb'],
    ['--t-salmon', '#fdf5f2'],
    ['--t-butter', '#fcf9eb'],
    ['--t-sky-b', '#e6e6e1'],
    ['--t-salmon-b', '#e6e6e1'],
    ['--t-butter-b', '#e6e6e1'],
  ])('row 14: light %s is %s', (name, literal) => {
    expect(lightTok.get(name)).toBe(literal);
  });
});

describe('MF-27/T1 light-only CSS (rows 2, 3, 5, 7, 8, 10, 11, 12, 13, 15)', () => {
  it('row 3: the active nav link has font-weight 600 in light', () => {
    expect(last(pick({ lightOnly: true, has: /\.nav-link\.active$/ }), 'font-weight')).toBe('600');
  });

  it('row 2: the logo mark is 12px in light', () => {
    expect(last(pick({ end: '.logo' }), 'font-size')).toBe('12px');
  });

  it('row 7: the headline is 34px / 600 / -0.025em in light on desktop', () => {
    const r = pick({ lightOnly: true, end: '.headline h1', phone: false });
    expect(last(r, 'font-size')).toBe('34px');
    expect(last(r, 'font-weight')).toBe('600');
    expect(last(r, 'letter-spacing')).toBe('-0.025em');
  });

  it('row 7: the headline is 28px under 640px in light', () => {
    expect(last(pick({ lightOnly: true, end: '.headline h1', phone: true }), 'font-size')).toBe('28px');
  });

  it('row 8: the This cycle stat value is 700 weight, -0.02em, 28px in light', () => {
    const r = pick({ lightOnly: true, has: /\.scard-big$/, phone: false });
    expect(last(r, 'font-weight')).toBe('700');
    expect(last(r, 'letter-spacing')).toBe('-0.02em');
    expect(last(r, 'font-size') ?? '').toContain('28px');
  });

  it('row 8: the This cycle stat value is 22px under 640px in light', () => {
    expect(last(pick({ lightOnly: true, has: /\.scard-big$/, phone: true }), 'font-size') ?? '').toContain('22px');
  });

  it('row 8: the stat card is min-height 138px with padding 18px 20px in light', () => {
    const r = pick({ lightOnly: true, has: /\.scard$/, phone: false });
    expect(last(r, 'min-height')).toBe('138px');
    expect(last(r, 'padding')).toBe('18px 20px');
  });

  it('row 8: the stat card is min-height 118px under 640px in light', () => {
    expect(last(pick({ lightOnly: true, has: /\.scard$/, phone: true }), 'min-height')).toBe('118px');
  });

  it('row 5: the sidebar count badge .cnt has no border in light', () => {
    expect(last(pick({ end: '.cnt' }), 'border', 'border-color') ?? '').toMatch(/transparent|none|^0/);
  });

  it('row 11: the status chip .cchip has no outline in light', () => {
    expect(last(pick({ end: '.cchip' }), 'border', 'border-color') ?? '').toMatch(/transparent|none|^0/);
  });

  it('row 10: a category row (.row.cat-stripe) has a 4px left border in var(--cat) in light', () => {
    const v = last(pick({ has: /\.row\.cat-stripe/, phone: false }), 'border-left');
    expect(v ?? '').toBe('4px solid var(--cat)');
  });

  it('row 12: the donut track and slice stroke-width is 5.6 in light', () => {
    expect(last(pick({ end: '.donut-track' }), 'stroke-width')).toBe('5.6');
    expect(last(pick({ end: '.donut-slice' }), 'stroke-width')).toBe('5.6');
  });

  it('row 12: the legend swatch is a round dot (50%) in light', () => {
    expect(last(pick({ end: '.swatch' }), 'border-radius')).toBe('50%');
  });

  it('row 13: .mcc-none is hidden under 640px', () => {
    expect(last(pick({ has: /\.mcc-none$/, phone: true }), 'display')).toBe('none');
  });

  // Superseded by the operator's axe ruling 2026-12-10 (B, through Juice gen_XFFbPMmG8oys2TBuccSBO8UE): was var(--ink-3)
  it('row 13: .mcc-none uses --ink-quiet (#71716a, AA on the butter tint) in light', () => {
    const r = pick({ has: /\.mcc-none$/ });
    expect(last(r, 'color')).toBe('var(--ink-quiet)');
    expect(lightTok.get('--ink-quiet')).toBe('#71716a');
    expect(darkTok.has('--ink-quiet')).toBe(true);
  });

  it('row 2: the logo mark sits on --logo-mark (#b94a2c, white text at AA) in light', () => {
    expect(last(pick({ end: '.logo' }), 'background')).toBe('var(--logo-mark)');
    expect(lightTok.get('--logo-mark')).toBe('#b94a2c');
    expect(darkTok.has('--logo-mark')).toBe(true);
  });

  it('row 15: the phone category row is one flex line with a 4px stripe in light', () => {
    const r = pick({ has: /\.row\.cat-stripe:not\(\.cat\)$/, phone: true });
    expect(last(r, 'display')).toBe('flex');
    expect(last(r, 'border-left') ?? '').toBe('4px solid var(--cat)');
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
