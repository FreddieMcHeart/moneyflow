// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

// MF-29/T6 review finding 1: while a Plan row is being edited, the generic
// editor-row first-cell rule must not take the category stripe colour away.
const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m, i) => ({ i, sel: m[1].trim(), body: m[2] }));

describe('MF-29/T6 review: stripe keeps the category colour in an editing row', () => {
  it('an unprefixed rule gives td.cat-stripe in an editing row border-left-color var(--cat), after the generic editor rule', () => {
    const generic = rules.filter((r) => /tr:has\(\.plan-editor\) td:first-child/.test(r.sel) && /border-left-color/.test(r.body));
    const keep = rules.filter(
      (r) => !r.sel.includes('data-theme=') && /:has\(\.plan-editor\)[^,]*td\.cat-stripe/.test(r.sel) && /border-left-color:\s*var\(--cat\)/.test(r.body),
    );
    expect(keep.length).toBeGreaterThan(0);
    expect(Math.max(...keep.map((r) => r.i))).toBeGreaterThan(Math.max(-1, ...generic.map((r) => r.i)));
  });
});
