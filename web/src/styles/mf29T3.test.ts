import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-29/T3 (red): one token set and the shell. jsdom does not apply stylesheets, so the CSS text is read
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

// [token, light, dark]; every token keeps its name in both blocks, dark only changes the value (spec rule 1)
const TOKENS: [string, string, string][] = [
  ['--accent', '#c27937', '#c27937'],
  ['--fill-strong', '#ad6228', '#ad6228'],
  ['--fill-strong-hover', '#96541f', '#96541f'],
  ['--on-fill-strong', '#ffffff', '#ffffff'],
  ['--accent-ink', '#96541f', '#d98b4a'],
  ['--nav-active-bg', 'var(--fill-strong)', 'var(--fill-strong)'],
  ['--nav-active-ink', 'var(--on-fill-strong)', 'var(--on-fill-strong)'],
  ['--nav-hover-bg', '#f0eef0', '#26221f'],
  ['--nav-ink', 'var(--ink-3)', '#9d9289'], // dark matches the Penpot export (v3), no longer an alias of --ink-3
  ['--logo-mark', 'var(--fill-strong)', 'var(--fill-strong)'],
  ['--page', '#fafafa', '#191715'],
  ['--page-glow', 'none', 'radial-gradient(520px 360px at 94% 6%, rgba(56, 32, 14, 0.72), transparent 72%), radial-gradient(520px 360px at 14% 94%, rgba(22, 38, 54, 0.65), transparent 72%)'],
  ['--bg-side', '#fdfcfd', '#161412'],
  ['--line', '#eceaed', '#332e2a'],
  ['--bg', '#ffffff', '#211e1b'],
  ['--row', '#ffffff', '#282420'],
  ['--inner-bg', '#fafafa', '#282420'],
  ['--row-border', '#eceaed', '#36302b'],
  ['--ink', '#171519', '#ebe4dc'],
  ['--ink-2', '#5d5b5e', '#c4bab0'],
  ['--ink-3', '#6a666e', '#aba095'],
  ['--ink-quiet', 'var(--ink-3)', '#9d9289'], // dark matches the Penpot export (v3), no longer an alias of --ink-3
  ['--chip-bg', '#f0eef0', '#3a332d'],
  ['--toggle-track', '#f0eef0', '#282420'],
  ['--track-bg', '#e9e7ea', '#36302b'],
  ['--ok', '#1f6b36', '#72d490'],
  ['--ok-bg', '#e3f4e6', 'rgba(74,181,108,.16)'],
  ['--btn-bg', '#ffffff', '#282420'],
  ['--border-control', '#e5e2e7', '#3a342f'],
  ['--salmon', '#f7c3aa', '#47291c'],
  ['--butter', '#f7e082', '#46341a'],
  ['--rose', '#f7bce4', '#45223a'],
  ['--sky', '#a4cdfb', '#1b314b'],
  ['--salmon-b', '#f7c3aa', '#5e3826'],
  ['--butter-b', '#f7e082', '#5c4522'],
  ['--rose-b', '#f7bce4', '#5c2f4d'],
  ['--sky-b', '#a4cdfb', '#28466a'],
  ['--t-sky', 'var(--bg)', 'var(--bg)'],
  ['--t-salmon', 'var(--bg)', 'var(--bg)'],
  ['--t-butter', '#fff5df', '#33241b'],
  ['--t-plan', '#fbf8f1', 'var(--bg)'],
  ['--t-sky-b', 'var(--line)', 'var(--line)'],
  ['--t-salmon-b', 'var(--line)', 'var(--line)'],
  ['--t-butter-b', '#f3e2bc', '#4d3526'],
  ['--review-border', '#f3e2bc', '#4d3526'],
  ['--tabbar-bg', 'var(--bg-side)', 'var(--bg-side)'],
];

describe('MF-29/T3 token table: light block', () => {
  it.each(TOKENS.map(([n, l]) => [n, l]))('%s is %s', (name, v) => {
    expect(canon(lightTok.get(name)), name + ' in :root').toBe(canon(v));
  });
});

// light-only declarations: dark inherits them (no redeclaration)
describe('MF-29/T3 radii', () => {
  it.each([['--r-card', '14px'], ['--r-row', '9px']])('%s is %s in :root and not redeclared in dark', (name, v) => {
    expect(lightTok.get(name)).toBe(v);
    expect(darkTok.has(name)).toBe(false);
  });
});

describe('MF-29/T3 token table: dark block', () => {
  it.each(TOKENS.map(([n, , d]) => [n, d]))('%s is %s', (name, v) => {
    expect(canon(darkTok.get(name)), name + ' in :root[data-theme="dark"]').toBe(canon(v));
  });
});

describe('MF-29/T3 parity and fonts', () => {
  it('the accent tokens are declared with the same names in both blocks', () => {
    for (const n of ['--accent', '--accent-ink', '--nav-hover-bg', '--fill-strong', '--on-fill-strong']) {
      expect(lightTok.has(n) && darkTok.has(n), n + ' missing in a block').toBe(true);
    }
  });

  it('the dark block declares no token the light block lacks (reverse parity)', () => {
    const extra = [...darkTok.keys()].filter((k) => !lightTok.has(k));
    expect(extra, 'only in dark: ' + extra.join(', ')).toEqual([]);
  });

  it('every token of the table is in both blocks (guard against a vacuous parity pass)', () => {
    const missing = TOKENS.map(([n]) => n).filter((n) => !lightTok.has(n) || !darkTok.has(n));
    expect(missing, 'missing: ' + missing.join(', ')).toEqual([]);
  });

  it('--fs-h1 is deleted from both blocks', () => {
    expect(lightTok.has('--fs-h1')).toBe(false);
    expect(darkTok.has('--fs-h1')).toBe(false);
  });

  it('--f-ui starts with "Inter" in light and dark does not redeclare it', () => {
    expect(lightTok.get('--f-ui') ?? '').toMatch(/^"Inter",/);
    expect(darkTok.has('--f-ui')).toBe(false);
  });

  it('app.css has no @fontsource/dm-sans import', () => {
    expect(appCss).not.toMatch(/@import[^;]*@fontsource\/dm-sans/);
  });

  it.each(['400', '500', '600'])('app.css imports @fontsource/inter/%s.css', (w) => {
    expect(appCss).toMatch(new RegExp("@import\\s+['\"]@fontsource/inter/" + w + "\\.css['\"]"));
  });

  it('package.json depends on @fontsource/inter', () => {
    const pkg = JSON.parse(readFileSync('package.json', 'utf8')) as { dependencies?: Record<string, string> };
    expect(pkg.dependencies?.['@fontsource/inter']).toBeDefined();
  });
});

describe('MF-29/T3 theme overrides that must be gone', () => {
  it('the logo rule has no dark override', () => {
    expect(themed(/\.logo$/)).toEqual([]);
  });
  it('the brand rule has no dark override', () => {
    expect(themed(/\.brand$/)).toEqual([]);
  });
  it('the nav active state has no theme override (rule, count badge, tab bar)', () => {
    expect(themed(/\.nav-link\.active/)).toEqual([]);
    expect(themed(/\.tabbar \.nav-link/)).toEqual([]);
  });
  it('the headline has no theme override', () => {
    expect(themed(/\.headline h1/)).toEqual([]);
  });
  it('.panel-link, .plan-editor .btn-primary and .al-save have no theme override', () => {
    expect(themed(/\.panel-link/)).toEqual([]);
    expect(themed(/\.plan-editor \.btn-primary/)).toEqual([]);
    expect(themed(/\.al-save/)).toEqual([]);
  });
  it('.cnt, .chip-cat and .chip-none have no light override', () => {
    expect(themed(/\.cnt$|\.chip-cat(-none)?$/)).toEqual([]);
  });
  it('[data-theme] lines in app.css: at most 57 dark and 19 light after T3 (62322c8: 64 and 24)', () => {
    const lines = appCss.split('\n');
    const dark = lines.filter((l) => l.includes('[data-theme="dark"]')).length;
    const light = lines.filter((l) => l.includes('[data-theme="light"]')).length;
    expect({ dark: dark <= 57, light: light <= 19, counts: { dark, light } }).toEqual({ dark: true, light: true, counts: { dark, light } });
  });
});

describe('MF-29/T3 shell CSS from the base rules', () => {
  const val = (rules: Rule[], ...p: string[]) => canon(last(rules, ...p));

  it('.nav-link has radius 11px', () => {
    expect(last(exact('.nav-link'), 'border-radius')).toBe('var(--r-row)');
  });
  it('.nav-link.active weight 500, bg var(--nav-active-bg), ink var(--nav-active-ink)', () => {
    const r = exact('.nav-link.active');
    expect(last(r, 'font-weight')).toBe('500');
    expect(last(r, 'background')).toBe('var(--nav-active-bg)');
    expect(last(r, 'color')).toBe('var(--nav-active-ink)');
  });
  it('.nav-link.active .cnt: var(--nav-count-active-bg) behind a var(--on-fill-strong) number', () => {
    const r = exact('.nav-link.active .cnt');
    expect(val(r, 'background', 'background-color')).toBe(canon('var(--nav-count-active-bg)'));
    expect(last(r, 'color')).toBe('var(--on-fill-strong)');
  });
  it('.nav-link:hover:not(.active) uses var(--nav-hover-bg)', () => {
    expect(last(exact('.nav-link:hover:not(.active)'), 'background')).toBe('var(--nav-hover-bg)');
  });
  it('.panel-link text is var(--accent-ink)', () => {
    expect(last(exact('.panel-link'), 'color')).toBe('var(--accent-ink)');
  });
  it('the tab bar active link text is var(--accent-ink) under 640px', () => {
    expect(last(exact('.tabbar .nav-link.active', 'phone'), 'color')).toBe('var(--accent-ink)');
  });
  it('.al-save: text var(--on-fill-strong), disabled var(--btn-disabled-ink) (T8: .plan-editor .btn-primary is gone, the editor uses the T6 kit buttons)', () => {
    for (const s of ['.al-save']) {
      expect(last(exact(s), 'color'), s).toBe('var(--on-fill-strong)');
      expect(last(exact(s + ':disabled'), 'color'), s + ':disabled').toBe('var(--btn-disabled-ink)');
    }
  });
  it('.logo is a 26px square, radius 7px, on var(--logo-mark), 10px / 600', () => {
    const r = exact('.logo');
    expect(last(r, 'width')).toBe('26px');
    expect(last(r, 'height')).toBe('26px');
    expect(last(r, 'border-radius')).toBe('var(--r-sm)');
    expect(last(r, 'background')).toBe('var(--logo-mark)');
    expect(last(r, 'font-size')).toBe('calc(var(--fs-eyebrow) * var(--fs-scale))');
    expect(last(r, 'font-weight')).toBe('600');
  });
  it('.brand name is 13px / 600', () => {
    const r = exact('.brand');
    expect(last(r, 'font-size')).toBe('calc(var(--fs-body) * var(--fs-scale))');
    expect(last(r, 'font-weight')).toBe('600');
  });
  it('.headline h1 is 32px / 500 / -0.03em, with no 640px override', () => {
    const r = exact('.headline h1');
    expect(last(r, 'font-size')).toBe('var(--fs-title)');
    expect(last(r, 'font-weight')).toBe('500');
    expect(last(r, 'letter-spacing')).toBe('-0.03em');
    expect(last(exact('.headline h1', 'phone'), 'font-size')).toBeUndefined();
  });
  it('.cnt has no border, .chip-cat has a transparent one, .chip-none a var(--line) one', () => {
    expect(last(exact('.cnt'), 'border', 'border-color') ?? '').toBe('0');
    expect(last(exact('.chip-cat'), 'border', 'border-color') ?? '').toMatch(/transparent/);
    expect(last(exact('.chip-none'), 'border', 'border-color') ?? '').toContain('var(--line)');
  });
});

describe('MF-29/T3 theme toggle CSS (V5)', () => {
  it('.theme-toggle is 28x28, radius 8px, 1px var(--line) border, transparent, icon var(--ink-3), in the flow', () => {
    const r = exact('.theme-toggle');
    expect(last(r, 'width')).toBe('28px');
    expect(last(r, 'height')).toBe('28px');
    expect(last(r, 'border-radius')).toBe('var(--r-row)');
    expect(last(r, 'border')).toBe('1px solid var(--line)');
    expect(last(r, 'background')).toBe('transparent');
    expect(last(r, 'color')).toBe('var(--ink-3)');
    expect(last(r, 'position')).not.toBe('absolute');
  });
  it('.theme-toggle:hover is var(--ink) and its focus ring is var(--accent)', () => {
    expect(last(exact('.theme-toggle:hover'), 'color')).toBe('var(--ink)');
    expect(last(exact(':focus-visible'), 'outline') ?? '').toContain('var(--accent)'); // MF-38/T6: one global focus ring
  });
  it('the top bar toggle is hidden above 639px and shown under it', () => {
    expect(last(exact('.topbar .theme-toggle'), 'display')).toBe('none');
    const phone = last(exact('.topbar .theme-toggle', 'phone'), 'display');
    expect(phone, 'phone rule must set display').toBeDefined();
    expect(phone).not.toBe('none');
  });
});

describe('MF-29/T3 text never uses the fill colour', () => {
  it('no app.css rule sets color: var(--fill-strong) (text uses var(--accent-ink))', () => {
    const offenders = RULES.filter((r) => r.decls.get('color') === 'var(--fill-strong)').map((r) => r.selector);
    expect(offenders).toEqual([]);
  });
});
