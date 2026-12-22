// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync, readdirSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

// MF-29/T6 review 2 (2026-12-14). Important 1: from 640px up the sidebar stays, so the Months and Plan
// tables with table-layout: fixed squeeze below about 1100px (measured: Months 7-8 overflowing cells at 640,
// Plan 60 at 640 and 26 at 768). Between 640px and 1099px they take the phone layout: auto, and they scroll.
// Nit 6: the repo is public, so no source file may point at a local path.
const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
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
        i = open + 1; walk(j - 1, head.replace(/\s+/g, ' ')); i = j;
      } else {
        const close = src.indexOf('}', open);
        out.push({ i: n++, sel: head.replace(/\s+/g, ' '), body: src.slice(open + 1, close), media });
        i = close + 1;
      }
    }
  };
  walk(src.length, '');
  return out;
}
const all = parse(css);
const declOf = (r: R, p: string) => new RegExp('(?:^|;|\\s)' + p + '\\s*:\\s*([^;]+)').exec(r.body)?.[1].trim();
const has = (r: R, sel: string) => r.sel.split(',').map((s) => s.trim()).includes(sel);
// a media block that covers 640px..1023px at least
const midRange = (r: R) => {
  const lo = /min-width:\s*(\d+)px/.exec(r.media), hi = /max-width:\s*(\d+)px/.exec(r.media);
  return !!hi && Number(hi[1]) >= 1023 && (!lo || Number(lo[1]) <= 640);
};

describe('MF-29/T6 review 2: Months and Plan tables do not squeeze between 640px and 1099px', () => {
  const cases: [string, Record<string, string>][] = [
    ['[aria-labelledby="months-overview"] .data-table', { 'table-layout': 'auto', 'min-width': '540px' }],
    ['[aria-labelledby="months-history"] .data-table', { 'table-layout': 'auto', 'min-width': '540px' }],
    ['[aria-labelledby="plan-ahead"] .data-table', { 'table-layout': 'auto', width: 'max-content', 'min-width': '100%' }],
  ];
  for (const [sel, want] of cases) {
    // Plan is auto at every width since its amounts overlapped, so its base rule already applies at 640-1023px.
    const everyWidth = sel.includes('plan-ahead');
    it(sel + ' takes auto layout at 640-1023px, after any fixed rule', () => {
      const base = all.filter((r) => !r.media && has(r, sel) && declOf(r, 'table-layout') === 'fixed');
      const last = Math.max(-1, ...base.map((r) => r.i));
      const mid = all.filter((r) => (midRange(r) || (everyWidth && !r.media)) && has(r, sel) && r.i > last);
      for (const [p, v] of Object.entries(want)) {
        expect(mid.map((r) => declOf(r, p)).filter(Boolean), sel + ' ' + p).toContain(v);
      }
    });
  }
});

describe('MF-29/T6 review 2: no local paths in the web sources', () => {
  it('no file under src names a local home or handoff path', () => {
    const bad = ['~/' + '.claude', '.claude/' + 'handoffs'];
    const files = (readdirSync('src', { recursive: true }) as string[]).filter((f) => /\.(ts|tsx|css)$/.test(f));
    const hits = files.filter((f) => bad.some((b) => readFileSync('src/' + f, 'utf8').includes(b)));
    expect(hits).toEqual([]);
  });
});
