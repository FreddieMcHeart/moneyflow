import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-56: the category stripe is a background layer, not a border. app.css is read as text; tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/\s+/g, ' ');

type Rule = { selectors: string[]; body: string };
const rules: Rule[] = [];
for (const m of appCss.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
  rules.push({ selectors: m[1].split(',').map((s) => s.trim()), body: m[2].trim() });
}
const bodyOf = (selector: string): string => rules.filter((r) => r.selectors.includes(selector)).map((r) => r.body).join(';');
const decls = (selector: string): [string, string][] =>
  bodyOf(selector)
    .split(';')
    .filter((d) => d.includes(':'))
    .map((d) => [d.slice(0, d.indexOf(':')).trim(), d.slice(d.indexOf(':') + 1).trim()]);
// the value of the last declaration among the given properties, so a later shorthand wins
const last = (selector: string, ...props: string[]): string | undefined => decls(selector).filter(([p]) => props.includes(p)).pop()?.[1];

const STRIPE = /linear-gradient\(var\(--cat\), ?var\(--cat\)\)[^,]*\/ ?3px 100% no-repeat/;

describe.each([
  ['the wide category group', '.cat-group', 'var(--r-row)', '3px'],
  ['the phone category row', '.cycle[data-layout] .row.cat-stripe:not(.cat)', 'var(--r-card)', 'calc(var(--s3) + 3px)'],
])('stripe of %s', (_name, selector, radius, offset) => {
  it('is a 3px background layer in var(--cat), with no raw colour', () => {
    expect(last(selector, 'background') ?? '').toMatch(STRIPE);
    expect(bodyOf(selector)).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i);
  });

  it('has no left border', () => {
    expect(last(selector, 'border', 'border-left')).toBe('0');
  });

  it('keeps its border radius', () => {
    expect(last(selector, 'border-radius')).toBe(radius);
  });

  it('keeps the inner left offset of ' + offset, () => {
    expect(last(selector, 'padding', 'padding-left')).toBe(offset);
  });
});

describe('the opener of a wide category', () => {
  it('covers only its own header row, so the lines under it stay clickable', () => {
    expect(last('.cat-group > .cat', 'position')).toBe('relative');
  });

  // a button is at least as wide as its longest word, so without this the name runs over the amount
  it('is no wider than its column, so a long name breaks', () => {
    expect(last('.cat-group .row-open', 'max-width')).toBe('100%');
  });
});
