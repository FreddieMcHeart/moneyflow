import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-38/T6: the kit on This cycle, Months and the shell (css half). Spec: t6-kit-notes.md.
// jsdom does not apply stylesheets, so the CSS text is read from disk. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');

type Rule = { sel: string; body: string; media: string | null };

const stripComments = (s: string): string => s.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '));

// Flat list of style rules; a rule inside one level of @media carries that media condition.
function parseRules(css: string): Rule[] {
  const src = stripComments(css);
  const out: Rule[] = [];
  const walk = (text: string, media: string | null) => {
    let i = 0;
    while (i < text.length) {
      const open = text.indexOf('{', i);
      if (open < 0) break;
      const head = text.slice(i, open).trim();
      let depth = 1;
      let j = open + 1;
      while (j < text.length && depth > 0) {
        if (text[j] === '{') depth++;
        else if (text[j] === '}') depth--;
        j++;
      }
      const inner = text.slice(open + 1, j - 1);
      if (head.startsWith('@media')) walk(inner, head.replace(/\s+/g, ' '));
      else if (!head.startsWith('@')) out.push({ sel: head.replace(/\s+/g, ' '), body: inner, media });
      i = j;
    }
  };
  walk(src, null);
  return out;
}
const rules = parseRules(appCss);
const sels = (r: Rule) => r.sel.split(',').map((s) => s.trim());
const top = (sel: string) => rules.filter((r) => r.media === null && sels(r).includes(sel));
const anyWith = (sel: string) => rules.filter((r) => sels(r).includes(sel));
const decl = (r: Rule | undefined, prop: string): string | undefined => {
  if (!r) return undefined;
  const m = new RegExp('(?:^|[;\\s])' + prop + '\\s*:\\s*([^;]+)', 'i').exec(r.body);
  return m ? m[1].trim() : undefined;
};
const declIn = (rs: Rule[], prop: string): string | undefined => {
  for (const r of rs) {
    const v = decl(r, prop);
    if (v !== undefined) return v;
  }
  return undefined;
};
const norm = (s: string | undefined) => (s ?? '').replace(/\s+/g, ' ').trim();

describe('MF-38/T6 css: buttons', () => {
  it('C9: .btn base is inline-flex, 34px high, padding 0 14px, radius and font-size from tokens, weight 500', () => {
    const base = top('.btn');
    expect(base.length).toBeGreaterThan(0);
    expect(declIn(base, 'display')).toBe('inline-flex');
    expect(declIn(base, 'height')).toBe('34px');
    expect(norm(declIn(base, 'padding'))).toBe('0 14px');
    expect(declIn(base, 'border-radius')).toBe('var(--r-row)');
    expect(norm(declIn(base, 'font-size'))).toBe('calc(var(--fs-body) * var(--fs-scale))');
    expect(declIn(base, 'font-weight')).toBe('500');
  });

  it('C9: the four variants exist: primary has the strong fill of the Kit board, secondary has a 1px border on transparent, ghost has no border, icon is a 34px square', () => {
    const primary = top('.btn-primary');
    const secondary = top('.btn-secondary');
    const ghost = top('.btn-ghost');
    const icon = top('.btn-icon');
    expect(top('.btn').length).toBeGreaterThan(0);
    expect(primary.length).toBeGreaterThan(0);
    expect(secondary.length).toBeGreaterThan(0);
    expect(ghost.length).toBeGreaterThan(0);
    expect(icon.length).toBeGreaterThan(0);
    expect(declIn(primary, 'background')).toBe('var(--fill-strong)');
    const primaryHover = rules.filter((r) => r.media !== null && sels(r).some((s) => s.startsWith('.btn-primary:hover')));
    expect(primaryHover.length).toBe(1);
    expect(declIn(primaryHover, 'background')).toBe('var(--fill-strong)');
    expect(declIn(secondary, 'border')).toMatch(/^1px solid/);
    expect(declIn(secondary, 'background')).toBe('transparent');
    expect(declIn(ghost, 'border')).toMatch(/^(0|none)\b/);
    expect(declIn(icon, 'width')).toBe('34px');
    expect(declIn(icon, 'padding')).toMatch(/^0\b/);
  });

  it('C9: a disabled .btn is a muted fill and muted ink with cursor not-allowed, no opacity (T7c V9)', () => {
    const dis = rules.filter((r) => sels(r).some((s) => /^\.btn(?![\w-]).*(:disabled|\[disabled\])/.test(s)));
    expect(dis.length).toBeGreaterThan(0);
    expect(declIn(dis, 'opacity')).toBeUndefined();
    expect(declIn(dis, 'color')).toBe('var(--btn-disabled-ink)');
    expect(declIn(dis, 'cursor')).toBe('not-allowed');
  });

  it('C9: .btn hover rules live only inside @media (hover: hover), and there is one', () => {
    const hovers = rules.filter((r) => sels(r).some((s) => /^\.btn(?![\w-]).*:hover/.test(s)));
    expect(hovers.length).toBeGreaterThan(0);
    for (const r of hovers) expect(r.media).toMatch(/\(hover:\s*hover\)/);
  });
});

describe('MF-38/T6 css: focus', () => {
  it('C6: one global :focus-visible rule with outline 2px solid and outline-offset 2px', () => {
    const g = top(':focus-visible');
    expect(g.length).toBeGreaterThan(0);
    expect(declIn(g, 'outline')).toBe('2px solid var(--accent)');
    expect(declIn(g, 'outline-offset')).toBe('2px');
  });

  it('V23: the per-element .sidebar-toggle:focus-visible copy is gone', () => {
    expect(anyWith('.sidebar-toggle:focus-visible')).toEqual([]);
  });

  it('V24: the per-element .theme-toggle:focus-visible copy is gone', () => {
    expect(anyWith('.theme-toggle:focus-visible')).toEqual([]);
  });

  it('O2: .sidebar-resize:focus-visible keeps only its inset offset (-2px), no outline of its own', () => {
    const r = anyWith('.sidebar-resize:focus-visible');
    expect(r.length).toBeGreaterThan(0);
    expect(declIn(r, 'outline-offset')).toBe('-2px');
    expect(declIn(r, 'outline')).toBeUndefined();
  });
});

describe('MF-38/T6 css: segmented, cards, panels', () => {
  it('§5a segmented: .segmented is a pill track and the old .toggle rules are gone', () => {
    const seg = top('.segmented');
    expect(seg.length).toBeGreaterThan(0);
    expect(declIn(seg, 'border-radius')).toBe('var(--r-pill)');
    const old = rules.filter((r) => sels(r).some((s) => /\.toggle(?![\w-])/.test(s)));
    expect(old.map((r) => r.sel)).toEqual([]);
  });

  it('C10: .stat-card and .panel take their radius from var(--r-card), every rule that sets one', () => {
    const cards = rules.filter((r) => sels(r).some((s) => /(^|\s)\.(panel|stat-card)$/.test(s)) && decl(r, 'border-radius') !== undefined);
    expect(rules.some((r) => sels(r).includes('.stat-card'))).toBe(true);
    expect(cards.length).toBeGreaterThanOrEqual(2);
    for (const r of cards) expect(decl(r, 'border-radius')).toBe('var(--r-card)');
  });

  it('C11: one padding each, panel 18px and stat card 15px, and no Months-only override of padding or min-height', () => {
    expect(declIn(top('.panel'), 'padding')).toBe('18px');
    expect(declIn(top('.stat-card'), 'padding')).toBe('15px');
    const months = rules.filter(
      (r) => sels(r).some((s) => s.includes('months-')) && (decl(r, 'padding') !== undefined || decl(r, 'min-height') !== undefined) && !sels(r).some((s) => /data-table|chip|panel-head/.test(s)),
    );
    expect(months.map((r) => r.sel)).toEqual([]);
  });

  it('C15 (fixed by T9): the stat figure font-size uses var(--fs-stat) and keeps white-space: nowrap', () => {
    const figs = rules.filter((r) => sels(r).some((s) => /(scard|stat-card)[^,]*big/.test(s)) && decl(r, 'font-size') !== undefined);
    expect(figs.length).toBeGreaterThan(0);
    const base = figs.filter((r) => r.media === null && sels(r).every((s) => !/months|data-layout/.test(s)));
    expect(norm(declIn(base, 'font-size'))).toContain('var(--fs-stat)');
    expect(declIn(base, 'white-space')).toBe('nowrap');
  });

  it('V17: no media rule lets the stat figure wrap at 390', () => {
    const mob = rules.filter((r) => r.media !== null && sels(r).some((s) => /scard-big/.test(s)));
    for (const r of mob) {
      expect(decl(r, 'white-space') ?? 'nowrap').toBe('nowrap');
      expect(decl(r, 'overflow-wrap')).toBeUndefined();
    }
  });
});

describe('MF-38/T6 css: shell and Months', () => {
  it('V11: .tab-dot uses the same background as the sidebar count badge', () => {
    const dot = declIn(anyWith('.tab-dot'), 'background');
    const badge = declIn(anyWith('.nav-link .cnt'), 'background');
    expect(dot).toBeDefined();
    expect(badge).toBeDefined();
    expect(dot).toBe(badge);
  });

  it('V13: inside the mobile media query the first column of the Months tables is sticky at left 0', () => {
    const sticky = rules.filter(
      (r) => r.media !== null && /max-width/.test(r.media) && sels(r).some((s) => s.includes('months-') && /(td|th):first-child/.test(s)) && decl(r, 'position') === 'sticky',
    );
    expect(sticky.length).toBeGreaterThan(0);
    expect(declIn(sticky, 'left')).toMatch(/^0(px)?$/);
  });

  it('V22: one global scrollbar rule: scrollbar-width thin, scrollbar-color var(--line) transparent', () => {
    const g = rules.filter((r) => r.media === null && sels(r).some((s) => ['*', 'html', ':root'].includes(s)) && decl(r, 'scrollbar-width') !== undefined);
    expect(g.length).toBeGreaterThan(0);
    expect(declIn(g, 'scrollbar-width')).toBe('thin');
    expect(norm(declIn(g, 'scrollbar-color'))).toBe('var(--line) transparent');
  });

  it('V27: on mobile the top bar centres its items and the logo row has no bottom margin pushing the toggle off centre', () => {
    const bar = rules.filter((r) => r.media !== null && sels(r).includes('.topbar'));
    expect(declIn(bar, 'align-items')).toBe('center');
    const brand = rules.filter((r) => r.media !== null && sels(r).includes('.topbar .brand'));
    expect(norm(declIn(brand, 'margin-bottom') ?? declIn(brand, 'margin'))).toMatch(/^0(px)?$/);
  });
});
