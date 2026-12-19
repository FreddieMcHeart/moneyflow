import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-30/T1 (red): CSS text pins for the collapsible sidebar (spec rules 3, 4, 6, 9, 10). jsdom applies no stylesheet,
// so the CSS text is read from disk (parseRules/parseDecls as in mf29T6Sizes.test.ts). Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');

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
const TABLET = '@media (min-width: 640px) and (max-width: 1099px)';
const SQUIRCLE = "M 25.6 0 c 5.0405 0 7.5607 0 9.4859 0.9809 a 9 9 0 0 1 3.9331 3.9331 c 0.9809 1.9252 0.9809 4.4454 0.9809 9.4859 L 40 25.6 c 0 5.0405 0 7.5607 -0.9809 9.4859 a 9 9 0 0 1 -3.9331 3.9331 c -1.9252 0.9809 -4.4454 0.9809 -9.4859 0.9809 L 14.4 40 c -5.0405 0 -7.5607 0 -9.4859 -0.9809 a 9 9 0 0 1 -3.9331 -3.9331 c -0.9809 -1.9252 -0.9809 -4.4454 -0.9809 -9.4859 L 0 14.4 c 0 -5.0405 0 -7.5607 0.9809 -9.4859 a 9 9 0 0 1 3.9331 -3.9331 c 1.9252 -0.9809 4.4454 -0.9809 9.4859 -0.9809 Z";

const squash = (s: string | undefined): string | undefined => s?.replace(/\s+/g, '');
// last declaration of prop among rules whose selector is exactly sel and whose media is exactly media (null = no media)
function decl(sel: string, prop: string, media: string | null = null): string | undefined {
  let v: string | undefined;
  for (const r of RULES) if (r.selector === sel && r.media === media && r.decls.has(prop)) v = r.decls.get(prop);
  return v;
}
function pin(sel: string, prop: string, want: string, media: string | null = null) {
  expect(squash(decl(sel, prop, media)), sel + ' ' + prop + (media ? ' in ' + media : '')).toBe(squash(want));
}

const COLLAPSED = '.sidebar[data-collapsed="true"]';

describe('MF-30/T1 sidebar CSS pins', () => {
  it('.sidebar: width var(--sidebar-w, 224px), sticky, top 0, height 100vh, flex column', () => {
    pin('.sidebar', 'width', 'var(--sidebar-w, 224px)');
    pin('.sidebar', 'position', 'sticky');
    pin('.sidebar', 'top', '0');
    pin('.sidebar', 'height', '100vh');
    pin('.sidebar', 'display', 'flex');
    pin('.sidebar', 'flex-direction', 'column');
  });

  it('collapsed: .sidebar[data-collapsed="true"] is 64px wide', () => {
    pin(COLLAPSED, 'width', '64px');
  });

  it('.sidebar .theme-toggle is 24x24 (scoped; the global one stays 28x28)', () => {
    pin('.sidebar .theme-toggle', 'width', '24px');
    pin('.sidebar .theme-toggle', 'height', '24px');
  });

  it('the global .theme-toggle stays 28x28', () => {
    pin('.theme-toggle', 'width', '28px');
    pin('.theme-toggle', 'height', '28px');
  });

  it('.sidebar .logo is 24x24 (scoped)', () => {
    pin('.sidebar .logo', 'width', '24px');
    pin('.sidebar .logo', 'height', '24px');
  });

  it('.sidebar .nav-link is 34px high when open', () => {
    pin('.sidebar .nav-link', 'height', '34px');
  });

  it('collapsed: .sidebar[data-collapsed="true"] .nav-link is 40x40', () => {
    pin(COLLAPSED + ' .nav-link', 'width', '40px');
    pin(COLLAPSED + ' .nav-link', 'height', '40px');
  });

  it('collapsed active link: ::before squircle with var(--nav-active-bg) and the exact clip-path of spec rule 6', () => {
    const sel = COLLAPSED + ' .nav-link.active::before';
    pin(sel, 'position', 'absolute');
    pin(sel, 'inset', '0');
    pin(sel, 'background', 'var(--nav-active-bg)');
    expect(decl(sel, 'clip-path')).toBe("path('" + SQUIRCLE + "')");
  });

  it('.vh is a visually hidden class: absolute, 1px x 1px, overflow hidden', () => {
    pin('.vh', 'position', 'absolute');
    pin('.vh', 'width', '1px');
    pin('.vh', 'height', '1px');
    pin('.vh', 'overflow', 'hidden');
  });

  it('640-1099px: the open sidebar is min(var(--sidebar-w), 200px)', () => {
    pin('.sidebar', 'width', 'min(var(--sidebar-w), 200px)', TABLET);
  });

  it('the stale "260px sidebar" comment is gone from app.css', () => {
    expect(appCss).not.toContain('260px sidebar');
  });

  // Plan Review Focus 4: the squircle clip sits on ::before only, so the focus ring on the link itself is never clipped.
  it('no clip-path on a .nav-link rule other than its ::before (guard: passes on the stub by design)', () => {
    const offenders = parseRules(appCss)
      .filter((r) => r.selector.includes('nav-link') && !r.selector.includes('::before') && r.decls.has('clip-path'))
      .map((r) => r.selector);
    expect(offenders).toEqual([]);
  });
});

// MF-30/T2 (red): the resize handle CSS (spec resize-handle rules).
describe('MF-30/T2 sidebar resize handle CSS', () => {
  it('.sidebar-resize: cursor col-resize, width 6px', () => {
    pin('.sidebar-resize', 'cursor', 'col-resize');
    pin('.sidebar-resize', 'width', '6px');
  });

  it('.sidebar-resize straddles the right edge: right -3px', () => {
    pin('.sidebar-resize', 'right', '-3px');
  });

  it('.sidebar-resize focus ring is var(--accent) (the global :focus-visible; MF-38/T6 O2)', () => {
    const vals = RULES.filter((r) => r.selector === ':focus-visible').flatMap((r) => [...r.decls.values()]);
    expect(vals.some((v) => v.includes('var(--accent)')), ':focus-visible rule with var(--accent)').toBe(true);
  });

  it('640-1099px: .sidebar-resize is display none', () => {
    pin('.sidebar-resize', 'display', 'none', TABLET);
  });
});
