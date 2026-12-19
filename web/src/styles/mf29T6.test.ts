import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-29/T6 (red): Plan and Categories, and app.css down to image-only theme lines (t6-design.md decisions 1-10). jsdom does not apply stylesheets, so the CSS text is read
// from disk. Tests run with cwd web/. Values exactly; a theme line is any selector that names [data-theme=...].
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
const noTheme = (r: Rule): boolean => !/data-theme=/.test(r.selector);
const PHONE = /max-width:\s*(?:639(?:\.98)?|640)px/;
const PIN = '[aria-labelledby="plan-ahead"] .data-table';

const lines = appCss.split('\n');

describe('MF-29/T6 decision 1 and rule 8: app.css keeps two theme lines, both images', () => {
  it('no [data-theme="light"] line remains in app.css', () => {
    expect(lines.filter((l) => l.includes('data-theme="light"')).map((l) => l.slice(0, 70))).toEqual([]);
  });

  // MF-32 spec section 6 rule 2 adds one dark rule that only switches the --cat* custom properties.
  it('exactly three [data-theme="dark"] lines remain (the comment line and the MF-32 category shade rule included)', () => {
    expect(lines.filter((l) => l.includes('data-theme="dark"')).map((l) => l.slice(0, 70))).toHaveLength(3);
  });

  it('the dark rules are the .al-select chevron and the .tx-toolbar label icon (background-image only), plus the MF-32 rule that sets only --cat* properties', () => {
    const dark = RULES.filter((r) => /data-theme="dark"/.test(r.selector));
    expect(dark.map((r) => r.selector).sort()).toEqual([':root[data-theme="dark"] *', '[data-theme="dark"] .al-select', '[data-theme="dark"] .tx-toolbar form.field-box label']);
    for (const r of dark) {
      if (r.selector === ':root[data-theme="dark"] *') expect([...r.decls.keys()].sort()).toEqual(['--cat', '--cat-ink', '--cat-over', '--cat-tint']);
      else expect([...r.decls.keys()], r.selector).toEqual(['background-image']);
    }
  });
});

describe('MF-29/T6 decision 3: category stripe', () => {
  it('the base td.cat-stripe rule sets border-left-color: var(--cat)', () => {
    const base = RULES.filter((r) => r.media === null && noTheme(r) && r.selector === '.card-rows .data-table td.cat-stripe');
    expect(last(base, 'border-left-color')).toBe('var(--cat)');
  });

  it('a Plan sub row first cell has a left border in var(--cat) from a rule that names no theme', () => {
    const sub = RULES.filter((r) => r.media === null && noTheme(r) && /tr\.plan-sub/.test(r.selector) && !/:has/.test(r.selector) && r.selector.endsWith('td:first-child'));
    const left = [last(sub, 'border-left'), last(sub, 'border-left-color')].filter((v) => v !== undefined).join(' ');
    expect(left).toMatch(/var\(--cat\)/);
  });
});

describe('MF-29/T6 decision 1: Plan header, dash and pinned column', () => {
  it('th[data-open-month] is var(--ink) / 500 from a rule that names no theme', () => {
    const open = RULES.filter((r) => r.selector.endsWith('th[data-open-month]') && noTheme(r));
    expect({ color: last(open, 'color'), weight: last(open, 'font-weight') }).toEqual({ color: 'var(--ink)', weight: '500' });
  });

  it('no th[data-open-month] rule takes the accent colour', () => {
    const accent = RULES.filter((r) => r.selector.endsWith('th[data-open-month]') && r.decls.get('color') === 'var(--accent-ink)');
    expect(accent.map((r) => r.selector)).toEqual([]);
  });

  it('.dash is var(--ink-3) from a rule that names no theme', () => {
    expect(last(RULES.filter((r) => r.selector === '.dash' && noTheme(r)), 'color')).toBe('var(--ink-3)');
  });

  it('the Plan editor-row first cell background is linear-gradient(var(--row-editing), var(--row-editing)), var(--plan-under)', () => {
    const r = RULES.filter((x) => x.media === null && noTheme(x) && x.selector === PIN + ' tr:has(.plan-editor) td:first-child');
    expect(last(r, 'background')).toBe('linear-gradient(var(--row-editing), var(--row-editing)), var(--plan-under)');
  });

  it('no rule hides Plan columns on a phone by nth-child', () => {
    const hide = RULES.filter((r) => r.media !== null && PHONE.test(r.media) && /plan-ahead/.test(r.selector) && /nth-child/.test(r.selector) && r.decls.get('display') === 'none');
    expect(hide.map((r) => r.selector)).toEqual([]);
  });

  it('guard: every colour in the pinned first-cell stack is an opaque 6-digit hex in both themes (MF-28)', () => {
    const resolve = (tok: Map<string, string>, name: string, depth = 0): string => {
      const v = tok.get(name) ?? '';
      const m = v.match(/^var\((--[\w-]+)\)$/);
      return m !== null && depth < 6 ? resolve(tok, m[1], depth + 1) : v;
    };
    const names = ['--row', '--row-editing', '--t-plan'];
    const got = (tok: Map<string, string>) => names.map((n) => /^#[0-9a-fA-F]{6}$/.test(resolve(tok, n)));
    expect({ light: got(lightTok), dark: got(darkTok) }).toEqual({ light: [true, true, true], dark: [true, true, true] });
  });
});

describe('MF-29/T6 decision 6: donut', () => {
  it('every stroke-width on .donut-track and .donut-slice is 26 (no themed 7.44; MF-29/T6 pass 3, was 19.3)', () => {
    const w = RULES.filter((r) => /\.donut-(track|slice)$/.test(r.selector) && r.decls.has('stroke-width')).map((r) => r.decls.get('stroke-width'));
    expect([...new Set(w)]).toEqual(['26']);
  });
});

describe('MF-29/T6 decision 7: search magnifier', () => {
  const base = RULES.filter((r) => r.selector === '.tx-toolbar form.field-box label' && noTheme(r));
  it('the base .tx-toolbar form.field-box label rule carries the magnifier with the #777777 stroke', () => {
    const bg = last(base, 'background-image') ?? '';
    expect({ circle: bg.includes('circle'), stroke: bg.includes('%23777777') }).toEqual({ circle: true, stroke: true });
  });
  it('the base rule holds the 22px padding and the no-repeat left-centre placement', () => {
    expect({ pad: last(base, 'padding-left'), repeat: last(base, 'background-repeat'), pos: last(base, 'background-position') }).toEqual({ pad: '22px', repeat: 'no-repeat', pos: 'left center' });
  });
});

describe('MF-29/T6 decision 9: Categories contrast tokens', () => {
  it.each([
    ['--btn-token-bg', '#5d5b5e'],
    ['--btn-hover', '#49474a'],
    ['--note-ink', '#6a666e'],
  ])('light %s is %s', (name, value) => {
    expect(canon(lightTok.get(name))).toBe(canon(value));
  });

  it('guard: the dark values of those three are unchanged', () => {
    expect(['--btn-token-bg', '--btn-hover', '--note-ink'].map((n) => canon(darkTok.get(n)))).toEqual(['#302d2c', '#3d3938', '#b98d55']);
  });
});

describe('MF-29/T6 decision 8: the --j-* tokens move to tokens.css', () => {
  // [name, light, dark]: today's values from the two .cat-page blocks of app.css (light 304-316, dark 489-500)
  const J: [string, string, string][] = [
    ['--j-inner', '#f6f6f3', '#1a1715'],
    ['--j-elevated', '#f1f0ec', '#2d2925'],
    ['--j-border', '#e6e6e1', '#ffffff12'],
    ['--j-border-strong', '#d4d3cc', '#5a5350'],
    ['--j-rule', '#ecebe6', '#2a2622'],
    ['--j-heading', '#141413', '#ebe4dc'],
    ['--j-soft', '#2c2c2a', '#ece5dd'],
    ['--j-muted', '#71716a', '#999999'],
    ['--j-dim', '#9a9a92', '#8f8a8a'],
    ['--j-red', '#d94336', '#ff8b80'],
    ['--j-accent-hover', '#2e2e33', '#c97736'],
  ];
  it.each(J)('%s is declared in both token blocks: light %s, dark %s', (name, light, dark) => {
    expect({ light: canon(lightTok.get(name)), dark: canon(darkTok.get(name)) }).toEqual({ light: canon(light), dark: canon(dark) });
  });

  it('no .cat-page rule declares a --j-* custom property', () => {
    const own = RULES.filter((r) => /\.cat-page$/.test(r.selector) && [...r.decls.keys()].some((k) => k.startsWith('--j-')));
    expect(own.map((r) => r.selector)).toEqual([]);
  });
});
