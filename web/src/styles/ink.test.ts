import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// jsdom does not apply stylesheets, so the rule text itself is asserted (MF-15 AC2).
// The spec says app.css?raw, but vitest returns '' for any stylesheet import (css processing off), so the file is read from disk; tests run with cwd web/.
const css: string = readFileSync('src/styles/app.css', 'utf8');
function ruleBody(selector: string): string {
  for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selectors = (m[1] ?? '').split(',').map((s) => s.trim());
    if (selectors.some((s) => s === selector || s.endsWith(' ' + selector))) return m[2] ?? '';
  }
  return '';
}

const FULL_INK = /(^|[;\s])color:\s*var\(--ink\)\s*(;|$)/;

describe('subcategory text uses full ink', () => {
  it('.cat.sub .cname holds color: var(--ink)', () => {
    expect(ruleBody('.cat.sub .cname')).toMatch(FULL_INK);
  });
  it('tr.plan-sub td:first-child holds color: var(--ink)', () => {
    expect(ruleBody('tr.plan-sub td:first-child')).toMatch(FULL_INK);
  });
});

describe('the Plan stripe is not overridden by the row border', () => {
  // .card-rows .data-table td:first-child sets border-left: 1px and outranks a bare .cat-stripe (MF-15 review M3).
  it('td.cat-stripe in a card-rows table holds the 4px category border, after the first-child rule', () => {
    const sel = '.card-rows .data-table td.cat-stripe';
    expect(ruleBody(sel)).toMatch(/border-left:\s*4px solid var\(--cat\)/);
    expect(css.indexOf(sel)).toBeGreaterThan(css.indexOf('.card-rows .data-table td:first-child { border-left'));
  });
});
