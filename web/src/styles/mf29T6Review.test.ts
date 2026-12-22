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

// MF-29/T6 review (repro 2026-12-12): three cascade defects the CSS-text tests above could not see.
// Parse app.css into rules with source order and the enclosing @media condition.
type R = { i: number; sel: string; body: string; media: string };
function parse(src: string): R[] {
  const out: R[] = [];
  let i = 0, n = 0;
  const walk = (end: number, media: string) => {
    while (i < end) {
      const open = src.indexOf('{', i);
      if (open < 0 || open >= end) { i = end; return; }
      const head = src.slice(i, open).trim();
      if (head.startsWith('@media')) {
        let d = 1, j = open + 1;
        while (d > 0) { const c = src[j++]; if (c === '{') d++; else if (c === '}') d--; }
        const save = i; i = open + 1; walk(j - 1, head.replace(/\s+/g, ' ')); i = j; void save;
      } else {
        const close = src.indexOf('}', open);
        out.push({ i: n++, sel: head.replace(/\s+/g, ' '), body: src.slice(open + 1, close), media: media });
        i = close + 1;
      }
    }
  };
  walk(src.length, '');
  return out;
}
const all = parse(css);
const declOf = (r: R, p: string) => new RegExp('(?:^|;|\\s)' + p + '\\s*:\\s*([^;]+)').exec(r.body)?.[1].trim();
const PLAN_TH = '[aria-labelledby="plan-ahead"] .data-table th:first-child';
const phone = (r: R) => /max-width:\s*639px/.test(r.media);
const desktopOnly = (r: R) => /min-width:\s*640px/.test(r.media);

describe('MF-29/T6 review: phone rules are not overridden by later equal-specificity base rules', () => {
  it('Important 1: Plan category column 164px on phones (base 200px rule scoped to min-width 640px, or phone rule later in source)', () => {
    const base = all.filter((r) => r.sel.split(',').map((s) => s.trim()).includes(PLAN_TH) && declOf(r, 'width') === '200px');
    const mobile = all.filter((r) => phone(r) && r.sel.includes('plan-ahead') && declOf(r, 'width') === '164px');
    expect(base.length, 'base 200px rule not found').toBeGreaterThan(0);
    expect(mobile.length, 'phone 164px rule not found').toBeGreaterThan(0);
    for (const b of base) {
      const scoped = desktopOnly(b);
      const beaten = mobile.every((m) => m.i > b.i);
      expect(scoped || beaten, 'base 200px rule at #' + b.i + ' applies on phones and comes after the 164px rule').toBe(true);
    }
  });

  it('Important 2: Transactions cell padding on phones is var(--s3) (base 8.5px 11px rules scoped to min-width 640px, or phone override later)', () => {
    for (const key of ['[aria-labelledby="tx-review"] .data-table td', '[aria-labelledby^="tx-group-"] .data-table td']) {
      const base = all.filter((r) => r.sel === key && declOf(r, 'padding') === '8.5px 11px');
      expect(base.length, key + ' base rule not found').toBeGreaterThan(0);
      for (const b of base) {
        const override = all.some((r) => phone(r) && r.i > b.i && r.sel.includes(key.split(' ')[0]) && /\btd\b/.test(r.sel) && declOf(r, 'padding') === 'var(--s3)');
        expect(desktopOnly(b) || override, key + ' padding 8.5px 11px beats the phone var(--s3)').toBe(true);
      }
    }
  });

  it('Nit 6 (operator 2026-12-13): Transactions tables use auto layout on phones with no min-width, so Account stays on screen and text wraps', () => {
    for (const sel of ['[aria-labelledby="tx-review"] .data-table', '[aria-labelledby^="tx-group-"] .data-table']) {
      const rs = all.filter((r) => phone(r) && r.sel.split(',').map((s) => s.trim()).includes(sel));
      expect(rs.length, sel + ' has no rule in @media (max-width: 639px)').toBeGreaterThan(0);
      expect(rs.some((r) => declOf(r, 'table-layout') === 'auto'), sel + ' table-layout auto on phones').toBe(true);
      const onPhone = all.filter((r) => !desktopOnly(r) && r.sel.split(',').map((s) => s.trim()).includes(sel));
      const mw = onPhone.map((r) => declOf(r, 'min-width')).filter((v) => v !== undefined && v !== null);
      expect(mw, sel + ' sets a min-width that applies on phones').toEqual([]);
    }
    expect(all.some((r) => r.sel === '.data-table-wrap' && declOf(r, 'overflow-x') === 'auto')).toBe(true);
  });
});

describe('MF-29/T6 review: Plan table scrolls on phones instead of collapsing its month columns', () => {
  it('a phone rule after the base table-layout: fixed rule gives the Plan table table-layout auto and width auto or max-content', () => {
    const PIN = '[aria-labelledby="plan-ahead"] .data-table';
    const named = (r: R) => r.sel.split(',').map((s) => s.trim()).includes(PIN);
    const base = all.filter((r) => !r.media && named(r) && declOf(r, 'table-layout') === 'fixed');
    expect(base.length, 'base fixed Plan table rule not found').toBeGreaterThan(0);
    const last = Math.max(...base.map((r) => r.i));
    const fix = all.filter((r) => phone(r) && named(r) && r.i > last && declOf(r, 'table-layout') === 'auto' && ['auto', 'max-content'].includes(declOf(r, 'width') ?? ''));
    expect(fix.length, 'no phone rule after the base rule sets table-layout auto + width auto/max-content on the Plan table').toBeGreaterThan(0);
  });
});
