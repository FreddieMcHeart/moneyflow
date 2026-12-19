import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-38/T8 review findings 8 and 9. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/\s+/g, ' ');
const rules: { selectors: string[]; body: string }[] = [];
for (const m of appCss.matchAll(/([^{}]+)\{([^{}]*)\}/g)) rules.push({ selectors: m[1].split(',').map((s) => s.trim()), body: m[2].trim() });
const body = (sel: string) => rules.filter((r) => r.selectors.includes(sel)).map((r) => r.body).join(';');

describe('review 9: no wrapper rule can reach an input.field', () => {
  it('R9: the only selectors that name .field are the kit input rules', () => {
    const allowed = ['.field', '.field::placeholder', '.tx-toolbar input.field', '.plan-editor-amount.has-error .field', '.al-amount.has-error .field'];
    const names = rules.flatMap((r) => r.selectors).filter((s) => /\.field(?![\w-])/.test(s));
    expect(names.filter((s) => !allowed.includes(s))).toEqual([]);
  });
});

describe('review 8: pins kept for values that still live in app.css', () => {
  it('R8: .cat-token input shares the one input padding (T7c C13)', () => {
    expect(body('.cat-token input')).toMatch(/padding:\s*0 var\(--s3\)/);
  });
  it('R8: the toolbar search input sits inside its wrapper: height auto, no padding', () => {
    expect(body('.tx-toolbar input.field')).toMatch(/height:\s*auto/);
    expect(body('.tx-toolbar input.field')).toMatch(/padding:\s*0\b/);
  });
});

describe('icon buttons', () => {
  it('icon buttons: .btn-icon padding 0 wins over .btn-ghost padding', () => {
    const spec = (s: string) => (s.match(/\.[\w-]+/g) ?? []).length;
    const ghostIdx = rules.map((r, i) => (r.selectors.includes('.btn-ghost') && /(^|;)\s*padding:/.test(r.body) ? i : -1)).filter((i) => i >= 0);
    const lastGhost = Math.max(...ghostIdx);
    const winners = rules.filter((r, i) =>
      /(^|;)\s*padding:\s*0\s*(;|$)/.test(r.body) &&
      r.selectors.some((s) => /\.btn-icon(?![\w-])/.test(s) && (spec(s) > 1 || i > lastGhost)));
    expect(winners.length).toBeGreaterThan(0);
  });
});
