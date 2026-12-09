import { describe, expect, it } from 'vitest';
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
  ['--border-control', '#dddddd'],
  ['--border-control-hover', '#c8c1b4'],
  ['--btn-bg', '#ffffff'],
  ['--btn-disabled-ink', '#888888'],
  ['--btn-ghost-bg', 'rgba(0, 0, 0, 0.04)'],
  ['--btn-ghost-hover-bg', 'rgba(0, 0, 0, 0.08)'],
  ['--btn-hover', '#7a7a70'],
  ['--btn-save-bg', '#f4b79e'],
  ['--btn-save-border', 'rgba(23, 23, 22, 0.12)'],
  ['--btn-save-disabled-bg', '#ece8e0'],
  ['--btn-save-hover-bg', '#eeaa8d'],
  ['--btn-subtle-hover-bg', '#faf9f6'],
  ['--btn-token-bg', '#8e8e83'],
  ['--btn-token-hover-bg', '#e6e5df'],
  ['--btn-token-hover-border', '#c2c0b8'],
  ['--btn-token-ink', '#ffffff'],
  ['--cat-input-bg', '#ffffff'],
  ['--cat-token-border', '#e5e0d4'],
  ['--chip-bg', '#ffffff'],
  ['--ctl-ink-muted', '#777777'],
  ['--error-ink', '#c94a4d'],
  ['--field-bg', '#fffdfa'],
  ['--field-border', '#c8c1b4'],
  ['--field-error-border', '#c94a4d'],
  ['--field-ink', '#333333'],
  ['--icon-btn-danger-hover-bg', 'rgba(217, 67, 54, 0.1)'],
  ['--icon-btn-hover-bg', 'rgba(0, 0, 0, 0.05)'],
  ['--kept-dot', '#67c48a'],
  ['--nav-active-bg', '#efefec'],
  ['--note-ink', '#888888'],
  ['--on-fill-strong', '#ffffff'],
  ['--placeholder-ink', '#888888'],
  ['--placeholder-ink-amount', '#aaaaaa'],
  ['--popover-bg', '#ffffff'],
  ['--row-border', 'rgba(0, 0, 0, 0.05)'],
  ['--row-editing', '#ffffff'],
  ['--row-editing-border', '#dddddd'],
  ['--scope-bg', '#faf8f8'],
  ['--scope-border', '#eeeeee'],
  ['--shadow-btn-primary', 'rgba(24, 24, 27, 0.12)'],
  ['--shadow-card-hover', 'rgba(0, 0, 0, 0.04)'],
  ['--shadow-color-dot-ring', 'rgba(0, 0, 0, 0.05)'],
  ['--shadow-popover', 'rgba(0, 0, 0, 0.12)'],
  ['--stat-ink-soft', 'rgba(24, 24, 27, 0.72)'],
  ['--track-bg', 'rgba(0, 0, 0, 0.06)'],
  ['--bg', '#ffffff'],
];

describe('MF-25/T1 tokens.css :root pins each light value', () => {
  it.each(LIGHT)('%s is %s', (name, literal) => {
    expect(declared(rootBlock(tokensCss), name), `${name} not declared in :root`).toBe(norm(literal));
  });
});
