import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-38/T9 (red): source-wide snap. Every font-size in app.css is one of the 6 type tokens and every
// border-radius is a radius token. Lead ruling 2026-12-19: nearest token, ties go UP.
// jsdom does not apply stylesheets, so the CSS text is read from disk. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');

const norm = (s: string): string => s.replace(/\s+/g, ' ').trim();
const src = appCss.replace(/\/\*[\s\S]*?\*\//g, ' ');

type Decl = { media: string | null; selector: string; prop: string; value: string };

// Flat list of declarations; media is the enclosing @media head (one nesting level), null at top level.
function parseDecls(css: string): Decl[] {
  const out: Decl[] = [];
  const stack: string[] = [];
  let buf = '';
  for (const ch of css) {
    if (ch === '{') {
      stack.push(norm(buf));
      buf = '';
    } else if (ch === '}') {
      const head = stack[stack.length - 1];
      if (buf.trim() && head !== undefined && !head.startsWith('@')) {
        const media = stack.length > 1 ? stack[0] : null;
        for (const d of buf.split(';')) {
          const i = d.indexOf(':');
          if (i < 0) continue;
          const prop = d.slice(0, i).trim();
          const value = norm(d.slice(i + 1));
          for (const sel of head.split(',')) out.push({ media, selector: norm(sel), prop, value });
        }
      }
      buf = '';
      stack.pop();
    } else buf += ch;
  }
  return out;
}

const decls = parseDecls(src);
const valuesOf = (selector: string, prop: string, media: string | null = null): string[] =>
  decls.filter((d) => d.selector === selector && d.prop === prop && d.media === media).map((d) => d.value);
const show = (d: Decl): string => `${d.media ? d.media + ' >> ' : ''}${d.selector} { ${d.prop}: ${d.value} }`;

const scaled = (tok: string): string => `calc(var(--fs-${tok}) * var(--fs-scale))`;
const FIT = /^min\(var\(--fs-stat\), calc\(100cqi \/ \(var\(--chars, 15\) \* 0\.6\)\)\)$/;
const FONT_OK = [
  /^calc\(var\(--fs-(eyebrow|small|body|h2)\) \* var\(--fs-scale\)\)$/,
  /^var\(--fs-(stat|title)\)$/,
  FIT,
];

describe('MF-38/T9 A: no raw px font-size', () => {
  it('every font-size is a type token (scaled under 18px, bare for stat/title) or the fit-to-width form', () => {
    const fontSizes = decls.filter((d) => d.prop === 'font-size');
    const bad = fontSizes.filter((d) => !FONT_OK.some((re) => re.test(d.value)));
    expect(fontSizes.length).toBeGreaterThan(0);
    expect(bad.map(show), `${bad.length} of ${fontSizes.length} font-size declarations are not a token`).toEqual([]);
  });
  it('the font: shorthand carries no raw px size (app.css has 8, all "inherit")', () => {
    const shorthand = decls.filter((d) => d.prop === 'font');
    const bad = shorthand.filter((d) => /\d(\.\d+)?px/.test(d.value));
    expect(shorthand.length).toBe(8);
    expect(bad.map(show)).toEqual([]);
  });
});

describe('MF-38/T9 B: font-size mapping, one real selector per raw value', () => {
  const M639 = '@media (max-width: 639px)';
  const M760 = '@media (max-width: 760px)';
  const cases: [raw: string, selector: string, media: string | null, want: string][] = [
    ['10 -> eyebrow', '.logo', null, scaled('eyebrow')],
    ['10.5 -> eyebrow', '.cchip', null, scaled('eyebrow')],
    ['11 -> small', '.segmented button', null, scaled('small')],
    ['11.5 -> small', '.pc', null, scaled('small')],
    ['12 -> body', '.headline-sub', null, scaled('body')],
    ['12.5 -> body', '.leg', null, scaled('body')],
    ['13 -> body', '.brand', null, scaled('body')],
    ['13.5 -> h2', '.cat-entry-name', null, scaled('h2')],
    ['14 -> h2', '.panel h2', null, scaled('h2')],
    ['15 -> h2', '.cat-rename-input', null, scaled('h2')],
    ['17 -> h2 (mobile)', '.cycle[data-layout] .ph h2', M639, scaled('h2')],
    ['bare 24 -> stat, no scale (mobile)', '.cycle[data-layout] .scard-big', M639, 'var(--fs-stat)'],
    ['bare 28 -> title, no scale (mobile)', '.page-title', M760, 'var(--fs-title)'],
    ['bare 32 -> title, no scale', '.headline h1', null, 'var(--fs-title)'],
    ['min(25px, fit) cap -> var(--fs-stat)', '.scard-big', null, 'min(var(--fs-stat), calc(100cqi / (var(--chars, 15) * 0.6)))'],
    ['min(23px, fit) cap -> var(--fs-stat)', '.months-stats .scard-big', null, 'min(var(--fs-stat), calc(100cqi / (var(--chars, 15) * 0.6)))'],
  ];
  for (const [name, selector, media, want] of cases) {
    it(`${name}: ${selector}`, () => {
      expect(valuesOf(selector, 'font-size', media)).toContain(want);
    });
  }
});

const RADIUS_PART = /^(0|var\(--r-(sm|row|card|pill|bar)\))$/;
const radiusOk = (v: string): boolean =>
  v === '0' || v === '50%' || v === 'inherit' || v.split(' ').every((p) => RADIUS_PART.test(p));

describe('MF-38/T9 C: no raw px border-radius', () => {
  it('every border-radius is var(--r-*), 0, 50%, or a compound of var(--r-*) and 0', () => {
    const radii = decls.filter((d) => d.prop === 'border-radius');
    const bad = radii.filter((d) => !radiusOk(d.value));
    expect(radii.length).toBeGreaterThan(0);
    expect(bad.map(show), `${bad.length} of ${radii.length} border-radius declarations are not a token`).toEqual([]);
  });
});

describe('MF-38/T9 D: radius mapping, one real selector per raw value', () => {
  // raw 2px and 999px do not occur in app.css today (only inside tokens), so they have no case here.
  const cases: [raw: string, selector: string, media: string | null, want: string][] = [
    ['4 -> r-sm', '.al-scope button', null, 'var(--r-sm)'],
    ['6 -> r-sm', '.sub-rename-input', null, 'var(--r-sm)'],
    ['7 -> r-sm', '.logo', null, 'var(--r-sm)'],
    ['8 -> r-row', '.cat-rename-input', null, 'var(--r-row)'],
    ['9 -> r-row', '.btn-token', null, 'var(--r-row)'],
    ['10 -> r-row', '.tx-toolbar .field', null, 'var(--r-row)'],
    ['11 -> r-row', '.nav-link', null, 'var(--r-row)'],
    ['12 -> r-card', '.color-popover', null, 'var(--r-card)'],
    ['14 -> r-card', '.category-card', null, 'var(--r-card)'],
    ['20 -> r-pill', '.add-category-panel', null, 'var(--r-pill)'],
    ['99 -> r-pill (mobile)', '.tab-dot', '@media (max-width: 639px)', 'var(--r-pill)'],
    ['var(--s2) (8px) -> r-row', '.select-option', null, 'var(--r-row)'],
  ];
  for (const [name, selector, media, want] of cases) {
    it(`${name}: ${selector}`, () => {
      expect(valuesOf(selector, 'border-radius', media)).toContain(want);
    });
  }
});

describe('MF-38/T9 E: no raw white', () => {
  // guard: passes before the change, white already gone at b07651f
  it('app.css has no #fff / #ffffff', () => {
    const hits = src.match(/#f{3}(f{3})?\b/gi) ?? [];
    expect(hits).toEqual([]);
  });
});
