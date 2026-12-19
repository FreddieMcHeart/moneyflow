import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-27/T3 (red): the light look of Plan. jsdom does not apply stylesheets, so the CSS text is read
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
const DARK = 'data-theme="dark"';
const LIGHT = 'data-theme="light"';

type Q = { end?: string; has?: RegExp; lightOnly?: boolean; shared?: boolean; phone?: boolean };
// Rules that apply in light: no dark prefix; lightOnly: the selector names [data-theme="light"].
function pick(q: Q): Rule[] {
  return RULES.filter((r) => {
    if (r.selector.includes(DARK)) return false;
    if (q.lightOnly && !r.selector.includes(LIGHT)) return false;
    if (q.shared && r.selector.includes('data-theme=')) return false; // MF-29/T6: the rule names no theme
    if (q.phone === true && !(r.media !== null && PHONE.test(r.media))) return false;
    if (q.phone === false && r.media !== null) return false;
    if (q.end !== undefined && !r.selector.endsWith(q.end)) return false;
    if (q.has !== undefined && !q.has.test(r.selector)) return false;
    return true;
  });
}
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

const exact = (sel: string, media: 'any' | 'none' = 'none'): Rule[] =>
  RULES.filter((r) => r.selector === sel && (media === 'any' || r.media === null));
const PLAN = /plan-ahead/;
const idx = (r: Rule): number => RULES.indexOf(r);

describe('MF-27/T3 Plan (rows 29-32)', () => {
  it('row 29: tokens.css :root has --t-plan = #fbf8f1', () => {
    expect(lightTok.get('--t-plan')).toBe('#fbf8f1');
  });

  it('row 29: tokens.css dark block has --t-plan equal to var(--bg) (MF-29/T3)', () => {
    expect(darkTok.get('--t-plan') ?? '').toBe('var(--bg)');
  });

  it('row 29: .panel-plan has background var(--t-plan), border-color var(--cat-token-border), and comes after .panel-cream', () => {
    const r = exact('.panel-plan');
    expect(r.length).toBeGreaterThan(0);
    expect(last(r, 'background')).toBe('var(--t-plan)');
    expect(last(r, 'border-color')).toBe('var(--cat-token-border)');
    const cream = exact('.panel-cream');
    expect(cream.length).toBeGreaterThan(0);
    expect(idx(r[0])).toBeGreaterThan(idx(cream[cream.length - 1]));
  });

  it('row 30: .plan-toggle span[aria-hidden="true"] is 11px / line-height 1 and no dark-prefixed copy remains', () => {
    const r = exact('.plan-toggle span[aria-hidden="true"]');
    expect(last(r, 'font-size')).toBe('calc(var(--fs-small) * var(--fs-scale))');
    expect(last(r, 'line-height')).toBe('1');
    expect(RULES.some((x) => x.selector === '[data-theme="dark"] .plan-toggle span[aria-hidden="true"]')).toBe(false);
  });

  it('row 31: plan-ahead th[data-open-month] has color var(--ink) and weight 500 from a rule that names no theme (MF-29/T6)', () => {
    const r = pick({ shared: true, has: PLAN, end: 'th[data-open-month]' });
    expect(last(r, 'color')).toBe('var(--ink)');
    expect(last(r, 'font-weight')).toBe('500');
  });

  it('row 31: no theme-prefixed rule sets the plan-ahead .data-table th weight (MF-29/T6: the shared th rule gives 500)', () => {
    const themed = RULES.filter((r) => r.selector.includes('data-theme=') && PLAN.test(r.selector) && r.selector.endsWith('.data-table th'));
    expect(themed.map((r) => r.selector)).toEqual([]);
  });

  it('row 32: plan-ahead :not(:has(.plan-editor)) td has padding 10px from a rule that names no theme (MF-29/T6)', () => {
    const r = pick({ shared: true, has: /plan-ahead.*:not\(:has\(\.plan-editor\)\).* td$/, end: ' td' });
    expect(last(r, 'padding')).toBe('10px');
  });
});

describe('MF-27/T3 review follow-up', () => {
  it('row 32: a Plan sub-row keeps its indent (padding-left var(--s6)) after the 10px cell rule, both from rules that name no theme (MF-29/T6)', () => {
    const idx = (re: RegExp) => RULES.findIndex((r) => !r.selector.includes('data-theme=') && r.selector.includes('plan-ahead') && re.test(r.selector));
    const pad = idx(/:not\(:has\(\.plan-editor\)\) td$/);
    const sub = idx(/tr\.plan-sub[^ ]* td:first-child$/);
    expect(sub, 'light plan-sub first-cell rule').toBeGreaterThan(-1);
    expect(RULES[sub].decls.get('padding-left')).toBe('var(--s6)');
    expect(sub).toBeGreaterThan(pad);
  });
});
