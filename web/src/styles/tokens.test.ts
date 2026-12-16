import { describe, expect, it } from 'vitest';
import paletteFixture from '../palette.fixture.json';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-25/T1: app.css holds no colour literal outside custom properties; tokens.css :root pins each light value.
// jsdom does not apply stylesheets, so the CSS text is read from disk. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');
const tokensCss: string = readFileSync('src/styles/tokens.css', 'utf8');

const norm = (s: string): string => s.replace(/\s+/g, ' ').trim();
const stripComments = (s: string): string => s.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '));
// An SVG data URL cannot use var(), so url(...) is out of scope; blank it but keep newlines.
const stripUrls = (s: string): string => s.replace(/url\((?:"[^"]*"|'[^']*'|[^)]*)\)/g, (m) => m.replace(/[^\n]/g, ' '));

const COLOUR = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(|\b(?:white|black)\b/;

type Offender = { line: number; selector: string; property: string; value: string };

function colourLiterals(css: string): Offender[] {
  const src = stripUrls(stripComments(css));
  const out: Offender[] = [];
  // Walk the text; track the selector (text before the last '{') and line numbers.
  let selector = '';
  let buf = '';
  let line = 1;
  let declLine = 1;
  const flush = () => {
    const decl = buf.trim();
    buf = '';
    const colon = decl.indexOf(':');
    if (colon < 0) return;
    const property = decl.slice(0, colon).trim();
    const value = norm(decl.slice(colon + 1));
    if (property.startsWith('--')) return;
    if (COLOUR.test(value)) out.push({ line: declLine, selector: norm(selector), property, value });
  };
  for (const ch of src) {
    if (ch === '\n') line++;
    if (ch === '{') {
      selector = buf;
      buf = '';
    } else if (ch === ';' || ch === '}') {
      flush();
      if (ch === '}') selector = '';
    } else {
      if (buf.trim() === '') declLine = line;
      buf += ch;
    }
  }
  flush();
  return out;
}

function rootBlock(css: string): string {
  const m = stripComments(css).match(/:root\s*\{([^}]*)\}/);
  return m?.[1] ?? '';
}
function declared(block: string, name: string): string | undefined {
  for (const d of block.split(';')) {
    const i = d.indexOf(':');
    if (i > 0 && d.slice(0, i).trim() === name) return norm(d.slice(i + 1));
  }
  return undefined;
}

describe('MF-25/T1 token rule (spec section 6)', () => {
  it('app.css has no colour literal outside custom properties', () => {
    const bad = colourLiterals(appCss);
    const shown = bad.slice(0, 20).map((o) => `${o.line} ${o.selector} ${o.property} ${o.value}`);
    expect(bad.length, `${bad.length} colour literals, first 20:\n${shown.join('\n')}`).toBe(0);
  });
});

// One entry per token of token-map.md tables 1 and 2: name -> exact light literal.
const LIGHT: [string, string][] = [
  ['--border-card-soft', '#dddddd'],
  ['--border-control', '#e5e2e7'],
  ['--border-control-hover', '#c8c1b4'],
  ['--btn-bg', '#ffffff'],
  ['--btn-disabled-ink', '#888888'],
  ['--btn-ghost-bg', 'rgba(0, 0, 0, 0.04)'],
  ['--btn-ghost-hover-bg', 'rgba(0, 0, 0, 0.08)'],
  ['--btn-hover', '#49474a'],
  ['--btn-save-bg', '#f4b79e'],
  ['--btn-save-border', 'rgba(23, 23, 22, 0.12)'],
  ['--btn-save-disabled-bg', '#ece8e0'],
  ['--btn-save-hover-bg', '#eeaa8d'],
  ['--btn-subtle-hover-bg', '#faf9f6'],
  ['--btn-token-bg', '#5d5b5e'],
  ['--btn-token-hover-bg', '#e6e5df'],
  ['--btn-token-hover-border', '#c2c0b8'],
  ['--btn-token-ink', '#ffffff'],
  ['--cat-input-bg', '#ffffff'],
  ['--cat-token-border', '#e5e0d4'],
  ['--chip-bg', '#f0eef0'],
  ['--ctl-ink-muted', '#777777'],
  ['--error-ink', '#c94a4d'],
  ['--field-bg', '#fffdfa'],
  ['--field-border', '#c8c1b4'],
  ['--field-error-border', '#c94a4d'],
  ['--field-ink', '#333333'],
  ['--icon-btn-danger-hover-bg', 'rgba(217, 67, 54, 0.1)'],
  ['--icon-btn-hover-bg', 'rgba(0, 0, 0, 0.05)'],
  ['--kept-dot', '#67c48a'],
  ['--nav-active-bg', 'var(--fill-strong)'],
  ['--note-ink', '#6a666e'],
  ['--on-fill-strong', '#ffffff'],
  ['--placeholder-ink', '#888888'],
  ['--placeholder-ink-amount', '#aaaaaa'],
  ['--popover-bg', '#ffffff'],
  ['--row-border', '#eceaed'],
  ['--row-editing', '#ffffff'],
  ['--row-editing-border', '#dddddd'],
  ['--scope-bg', '#faf8f8'],
  ['--scope-border', '#eeeeee'],
  ['--shadow-btn-primary', 'rgba(24, 24, 27, 0.12)'],
  ['--shadow-card-hover', 'rgba(0, 0, 0, 0.04)'],
  ['--shadow-color-dot-ring', 'rgba(0, 0, 0, 0.05)'],
  ['--shadow-popover', 'rgba(0, 0, 0, 0.12)'],
  ['--track-bg', '#e9e7ea'],
  ['--bg', '#ffffff'],
];

describe('MF-25/T1 tokens.css :root pins each light value', () => {
  it.each(LIGHT)('%s is %s', (name, literal) => {
    expect(declared(rootBlock(tokensCss), name), `${name} not declared in :root`).toBe(norm(literal));
  });
});

// MF-25/T2: dark set parity, color-scheme, figures in sans, dark chevron.
const cssNoComments = (css: string): string => stripComments(css);
// Body of the rule whose selector is exactly `sel` (the rule starts the file or follows a '}').
function ruleBody(css: string, sel: string): string | undefined {
  const esc = sel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+');
  const m = cssNoComments(css).match(new RegExp('(?:^|\\})\\s*' + esc + '\\s*\\{([^}]*)\\}'));
  return m?.[1];
}
function declarations(body: string | undefined): Map<string, string> {
  const out = new Map<string, string>();
  for (const d of (body ?? '').split(';')) {
    const i = d.indexOf(':');
    if (i > 0) out.set(d.slice(0, i).trim(), norm(d.slice(i + 1)));
  }
  return out;
}
const PLAIN_COLOUR = /^(?:#[0-9a-fA-F]{3,8}|(?:rgba?|hsla?)\([^)]*\))$/;
function isColour(value: string, decls: Map<string, string>, depth = 0): boolean {
  if (PLAIN_COLOUR.test(value)) return true;
  const v = value.match(/^var\((--[\w-]+)/);
  if (!v || depth > 5) return false;
  const next = decls.get(v[1]);
  return next !== undefined && isColour(next, decls, depth + 1);
}

describe('MF-25/T2 dark token parity', () => {
  const light = declarations(ruleBody(tokensCss, ':root'));
  const dark = declarations(ruleBody(tokensCss, ':root[data-theme="dark"]'));
  const lightColours = [...light].filter(([k, v]) => k.startsWith('--') && isColour(v, light)).map(([k]) => k);

  it('tokens.css :root has colour tokens to cover (guard against a vacuous pass)', () => {
    expect(lightColours.length).toBeGreaterThan(40);
  });

  it('every colour custom property in :root has a declaration under :root[data-theme="dark"]', () => {
    const missing = lightColours.filter((k) => !dark.has(k));
    expect(missing, `${missing.length} missing in dark, first 20: ${missing.slice(0, 20).join(', ')}`).toEqual([]);
  });

  it('every --j-* in tokens.css :root has a declaration under :root[data-theme="dark"] (MF-29/T6 decision 8)', () => {
    const js = [...light.keys()].filter((k) => k.startsWith('--j-'));
    expect(js.length).toBe(11);
    const missing = js.filter((k) => !dark.has(k));
    expect(missing, `missing in dark: ${missing.join(', ')}`).toEqual([]);
  });

  it(':root[data-theme="dark"] sets color-scheme: dark', () => {
    expect(dark.get('color-scheme')).toBe('dark');
  });

  it(':root[data-theme="dark"] sets --f-num: var(--f-ui) (figures in sans)', () => {
    expect(dark.get('--f-num')).toBe('var(--f-ui)');
  });

  it('app.css has a [data-theme="dark"] .al-select rule whose chevron is not the light #777777', () => {
    const body = ruleBody(appCss, '[data-theme="dark"] .al-select');
    expect(body, 'no [data-theme="dark"] .al-select rule').toBeDefined();
    const bg = declarations(body).get('background-image') ?? '';
    expect(bg).toContain('url(');
    expect(bg).not.toContain('%23777777');
  });
});

// MF-25/T2 review fix: the switch scrolls with the page (a fixed one covers content at 640-1280 once scrolled).
describe('MF-25/T2 review fixes in app.css', () => {
  const flat = norm(stripComments(appCss));
  it('the theme toggle is in the flow (MF-29/T3): neither position: absolute nor fixed in its base rule', () => {
    expect(flat).toMatch(/\.theme-toggle \{/);
    expect(flat).not.toMatch(/\.theme-toggle \{[^}]*position: absolute/);
    expect(flat).not.toMatch(/\.theme-toggle \{[^}]*position: fixed/);
  });
});

// MF-25/T2: the count text is span.cnt inside .k, and .cnt sets its own colour (#999999 on the active link is 1.10:1),
// so the readable-count rule must target .cnt (measured on the rendered page, not only on the rule text).
describe('MF-25/T2 active count colour lands on .cnt', () => {
  it('the base rule gives span.cnt on the active nav link var(--on-fill-strong), with no dark copy (MF-29/T3)', () => {
    const flat = norm(stripComments(appCss));
    expect(flat).toMatch(/(?:^|\} )\.nav-link\.active \.cnt \{[^}]*color: var\(--on-fill-strong\)/);
    expect(flat).not.toMatch(/\[data-theme="dark"\] \.nav-link\.active \.cnt/);
  });
});

describe('MF-25/T5 panel link (MF-29/T3: base rule, accent-ink as text)', () => {
  it('.panel-link colours with var(--accent-ink) in its base rule and has no dark copy', () => {
    const body = ruleBody(stripComments(appCss), '.panel-link');
    expect(body, 'no base .panel-link rule').toBeDefined();
    expect(body).toMatch(/color:\s*var\(--accent-ink\)/);
    expect(ruleBody(stripComments(appCss), '[data-theme="dark"] .panel-link')).toBeUndefined();
  });
});

describe('MF-32 stat cards and accent follow the Penpot file', () => {
  const block = (open: string): Record<string, string> => {
    const start = tokensCss.indexOf(open);
    expect(start, 'block not found: ' + open).toBeGreaterThanOrEqual(0);
    const body = tokensCss.slice(start + open.length, tokensCss.indexOf('}', start));
    const out: Record<string, string> = {};
    for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out[m[1]] = m[2].trim().toLowerCase();
    return out;
  };
  const want = paletteFixture.statCardsAndAccent as { light: Record<string, string>; dark: Record<string, string> };
  const cases: [string, string, Record<string, string>][] = [
    ['light', ':root {', want.light],
    ['dark', ':root[data-theme="dark"] {', want.dark],
  ];
  it.each(cases)('%s block holds every fixture value', (_theme, open, expected) => {
    const got = block(open);
    const diff: string[] = [];
    for (const [k, v] of Object.entries(expected)) if (got['--' + k] !== v.toLowerCase()) diff.push('--' + k + ': tokens.css ' + got['--' + k] + ', fixture ' + v.toLowerCase());
    expect(diff, diff.join('\n')).toEqual([]);
  });
});
