import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-56/T6: jsdom does not apply stylesheets, so the rule text is asserted. Tests run with cwd web/.
const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

type Rule = { selectors: string[]; decls: [string, string][]; at: string[] };

const norm = (s: string) => s.replace(/\s+/g, ' ').trim();

// Splits on a separator, but not inside brackets.
function split(s: string, sep: RegExp): string[] {
  const out = [''];
  let depth = 0;
  for (const ch of s) {
    if (ch === '(' || ch === '[') depth++;
    if (ch === ')' || ch === ']') depth--;
    if (depth === 0 && sep.test(ch)) out.push('');
    else out[out.length - 1] += ch;
  }
  return out.map(norm).filter(Boolean);
}

function parse(text: string): Rule[] {
  const rules: Rule[] = [];
  const at: string[] = [];
  const open: { head: string; body: string }[] = [];
  let buf = '';
  for (const ch of text) {
    if (ch === '{') {
      const cut = buf.lastIndexOf(';');
      if (open.length) open[open.length - 1]!.body += buf.slice(0, cut + 1);
      const head = norm(buf.slice(cut + 1));
      open.push({ head, body: '' });
      if (head.startsWith('@')) at.push(head);
      buf = '';
    } else if (ch === '}') {
      const block = open.pop()!;
      if (block.head.startsWith('@')) at.pop();
      else {
        const decls = split(block.body + buf, /;/).map((d): [string, string] => [norm(d.slice(0, d.indexOf(':'))), norm(d.slice(d.indexOf(':') + 1))]);
        rules.push({ selectors: split(block.head, /,/), decls, at: [...at] });
      }
      buf = '';
    } else buf += ch;
  }
  return rules;
}

const rules = parse(css);

// Whether a rule is in force at this width. @supports counts as yes; other media (hover, height, motion) as no.
function applies(rule: Rule, width: number): boolean {
  return rule.at.every((a) => {
    if (a.startsWith('@supports')) return true;
    if (!a.startsWith('@media')) return false;
    const parts = [...a.matchAll(/\((min|max)-width:\s*(\d+)px\)/g)];
    if (!parts.length || /max-height|hover|motion/.test(a)) return false;
    return parts.every(([, kind, px]) => (kind === 'min' ? width >= Number(px) : width <= Number(px)));
  });
}

// The value left after the cascade between rules of this same selector. Reads the padding shorthand for one side.
function value(selector: string, prop: string, width: number): string {
  let out = '';
  for (const r of rules) {
    if (!r.selectors.includes(selector) || !applies(r, width)) continue;
    for (const [p, v] of r.decls) {
      if (p === prop) out = v;
      else if (p === 'padding' && (prop === 'padding-top' || prop === 'padding-bottom')) {
        const sides = split(v, /\s/);
        out = prop === 'padding-top' ? sides[0]! : (sides[2] ?? sides[0]!);
      }
    }
  }
  return out;
}

const DESKTOP = 1440;
const TABLET = 900;
const PHONE = 390;

function expectUses(selector: string, prop: string, variable: string, widths: number[]) {
  for (const w of widths) expect(value(selector, prop, w), `${selector} ${prop} at ${w}px`).toContain(`var(${variable})`);
}

const PLAN = '[aria-labelledby="plan-ahead"]';
const MONTHS = '[aria-labelledby^="months-"]';
const inScrollSupports = (r: Rule) => r.at.some((a) => /^@supports \(\s*animation-timeline:\s*scroll\(\)\s*\)$/.test(a));
const isMask = (p: string) => /^(-webkit-)?mask(-image)?$/.test(p);

describe('decision 3: the safe-area variables', () => {
  it('--safe-top on :root is the top inset, 0px with none', () => {
    expect(value(':root', '--safe-top', DESKTOP)).toMatch(/^env\(\s*safe-area-inset-top\s*,\s*0px\s*\)$/);
  });
  it('--safe-bottom on :root is the bottom inset, 0px with none', () => {
    expect(value(':root', '--safe-bottom', DESKTOP)).toMatch(/^env\(\s*safe-area-inset-bottom\s*,\s*0px\s*\)$/);
  });
  it('the sidebar top padding takes --safe-top', () => expectUses('.sidebar', 'padding-top', '--safe-top', [DESKTOP, TABLET]));
  it('the sidebar bottom padding takes --safe-bottom', () => expectUses('.sidebar', 'padding-bottom', '--safe-bottom', [DESKTOP, TABLET]));
  it('the main column top padding takes --safe-top at every width', () => expectUses('.main', 'padding-top', '--safe-top', [DESKTOP, TABLET, PHONE]));
  it('the main column bottom padding takes --safe-bottom at every width', () => expectUses('.main', 'padding-bottom', '--safe-bottom', [DESKTOP, TABLET, PHONE]));
  it('the tab bar bottom padding takes --safe-bottom', () => expectUses('.tabbar', 'padding-bottom', '--safe-bottom', [PHONE]));
  it('the toast bottom takes --safe-bottom', () => expectUses('.toast', 'bottom', '--safe-bottom', [DESKTOP, TABLET]));
  for (const selector of ['.modal-backdrop', '.signin-layer', '.signin-page']) {
    it(`${selector} top padding takes --safe-top`, () => expectUses(selector, 'padding-top', '--safe-top', [DESKTOP, PHONE]));
    it(`${selector} bottom padding takes --safe-bottom`, () => expectUses(selector, 'padding-bottom', '--safe-bottom', [DESKTOP, PHONE]));
  }
  it('the copy bar keeps its content below the top inset, and its height leaves room for it', () => {
    const inset = /var\(--safe-top\)|env\(\s*safe-area-inset-top/;
    for (const w of [DESKTOP, PHONE]) {
      expect(value('.copy-bar', 'padding-top', w), `padding-top at ${w}px`).toMatch(inset);
      const height = value('.copy-bar', 'height', w);
      expect(height === '' || height === 'auto' || inset.test(height), `height at ${w}px is ${height}`).toBe(true);
    }
  });
  it('the pinned months row of Plan stops below the top inset', () => {
    // the row's view timeline takes its inset from scroll-padding, unless it has one of its own
    expect(value('html', 'scroll-padding-top', DESKTOP)).toContain('var(--safe-top)');
    expect(value('html:has(.copy-bar)', 'scroll-padding-top', DESKTOP)).toMatch(/36px \+ var\(--safe-top\)/);
    expect(rules.flatMap((r) => r.decls.filter(([p]) => p === 'view-timeline-inset'))).toEqual([]);
  });
  it('a focused element stops above the home bar, and lists read the bottom inset from here', () => {
    expect(value('html', 'scroll-padding-bottom', DESKTOP)).toBe('var(--safe-bottom)');
  });
  it('env() is read only by the two :root variables and for the copy bar', () => {
    const stray = rules.flatMap((r) =>
      r.decls
        .filter(([p, v]) => v.includes('env(') && !(r.selectors.join() === ':root' && (p === '--safe-top' || p === '--safe-bottom')) && !r.selectors.every((s) => s.includes('.copy-bar')))
        .map(([p, v]) => `${r.selectors.join()} { ${p}: ${v} }`),
    );
    expect(stray).toEqual([]);
  });
});

describe('decision 4: the strip under the clock', () => {
  const strip = (prop: string) => value('body::before', prop, DESKTOP);
  it('is fixed along the top, as tall as --safe-top', () => {
    expect(strip('content'), 'content').not.toBe('');
    expect(strip('position')).toBe('fixed');
    expect(strip('height')).toBe('var(--safe-top)');
    expect(strip('top') || strip('inset'), 'top edge').toMatch(/^0(px)?\b/);
  });
  it('fades from the page colour to transparent', () => {
    expect(strip('background') || strip('background-image')).toMatch(/linear-gradient\(.*var\(--page\).*transparent/);
  });
  it('lets a tap through', () => {
    expect(strip('pointer-events')).toBe('none');
  });
});

describe('decision 5: under the copy bar', () => {
  it('the app after the copy bar has --safe-top 0px', () => {
    expect(value('.copy-bar + .app', '--safe-top', DESKTOP)).toBe('0px');
  });
  it('the sidebar under the copy bar starts below the real inset', () => {
    // --safe-top is 0px in here, so the value has to come from env(), directly or through another :root variable
    let top = value('.copy-bar + .app .sidebar', 'top', DESKTOP);
    for (let i = 0; i < 5; i++) top = top.replace(/var\((--[\w-]+)[^()]*\)/g, (all, name: string) => (name === '--safe-top' ? all : value(':root', name, DESKTOP) || all));
    expect(top, 'top of the sidebar under the copy bar').toContain('env(safe-area-inset-top');
  });
});

describe('decision 6: tables fade where there is more', () => {
  const wrapMasks = () => rules.filter((r) => r.selectors.some((s) => s.endsWith('.data-table-wrap')) && r.decls.some(([p]) => isMask(p)));
  it('.data-table-wrap has a mask inside @supports (animation-timeline: scroll())', () => {
    expect(wrapMasks().filter((r) => inScrollSupports(r) && r.selectors.includes('.data-table-wrap')).length).toBeGreaterThan(0);
  });
  it('no table mask outside that @supports', () => {
    expect(wrapMasks().filter((r) => !inScrollSupports(r)).map((r) => r.selectors.join())).toEqual([]);
  });
  it('the fade is driven by the wrapper scrolling sideways', () => {
    const timelines = rules
      .filter((r) => inScrollSupports(r) && r.selectors.includes('.data-table-wrap'))
      .flatMap((r) => r.decls.filter(([p]) => p === 'animation-timeline' || p === 'animation').map(([, v]) => v));
    expect(timelines.join(' ; ')).toMatch(/scroll\(\s*(self\s+inline|inline\s+self)\s*\)/);
  });
  it('the fade is --s6 wide', () => {
    const fades = rules.flatMap((r) => r.decls.filter(([p]) => /fade|mask/.test(p)).map(([, v]) => v));
    expect(fades.join(' ; ')).toContain('var(--s6)');
  });
  const aboutFade = (r: Rule) => r.decls.some(([p, v]) => /fade|mask|^animation(-name)?$/.test(p) || /fade/.test(v));
  const ofWrap = (r: Rule, section: string) => r.selectors.some((s) => s.startsWith(section) && (s.endsWith('.data-table-wrap') || !s.includes(' ')));
  it('the Plan table has its own fade rule at every width, for no left fade', () => {
    expect(rules.filter((r) => !r.at.some((a) => a.startsWith('@media')) && aboutFade(r) && ofWrap(r, PLAN)).length).toBeGreaterThan(0);
  });
  it('the Months tables have their own fade rule where the column is pinned', () => {
    expect(rules.filter((r) => applies(r, PHONE) && !applies(r, 640) && aboutFade(r) && ofWrap(r, MONTHS)).length).toBeGreaterThan(0);
  });
  it('the Months tables keep the left fade where the column is not pinned', () => {
    expect(rules.filter((r) => applies(r, 640) && aboutFade(r) && ofWrap(r, MONTHS)).map((r) => r.selectors.join())).toEqual([]);
  });
});
