import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-38/T7a (red): V12 nowrap on every screen, V13 Transactions mobile table, V14 and V15 the Transactions
// category editor, PLAN-STICKY. CSS is read from disk (jsdom does not apply stylesheets). cwd is web/.
// Unlike mf38T6.test.ts the parser also walks @container blocks (rules carry the @container condition as media).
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
      if (head.startsWith('@media') || head.startsWith('@container')) walk(inner, head.replace(/\s+/g, ' '));
      else if (!head.startsWith('@')) out.push({ sel: head.replace(/\s+/g, ' '), body: inner, media });
      i = j;
    }
  };
  walk(src, null);
  return out;
}
const rules = parseRules(appCss);
const sels = (r: Rule) => r.sel.split(',').map((s) => s.trim());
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


const MOBILE = /max-width:\s*(639|640)px/;
const TX = (s: string) => /aria-labelledby(\^?)="tx-(review|group-)"/.test(s);

describe('MF-38/T7a V12: amounts and dates never wrap', () => {
  // Classes that render a money amount or a date (read from the .tsx files):
  // This cycle: .scard-big, .scard-cap .num, .donut-total, .leg .num, .l2 (spent / plan), .review-row .num, .coming-row .num, .cat-amounts
  // Tables (Months, Transactions, Plan, Categories): .data-table td / th, td.num, td.col-date (Transactions), .plan-amount (button inside a td)
  const GLOBAL_NUM = (r: Rule) => sels(r).includes('.num');
  const targets: { name: string; match: (s: string) => boolean }[] = [
    { name: '.scard-big', match: (s) => /\.scard-big(?![\w-])/.test(s) },
    { name: '.scard-cap .num', match: (s) => /\.scard-cap\s+\.num/.test(s) },
    { name: '.donut-total', match: (s) => /\.donut-total(?![\w-])/.test(s) },
    { name: '.leg .num', match: (s) => /\.leg\s+\.num/.test(s) },
    { name: '.l2', match: (s) => /\.l2(?![\w-])/.test(s) },
    { name: '.review-row .num', match: (s) => /\.review-row\s+\.num/.test(s) },
    { name: '.coming-row .num', match: (s) => /\.coming-row\s+\.num/.test(s) },
    { name: '.cat-amounts', match: (s) => /\.cat-amounts(?![\w-])/.test(s) && !/span/.test(s) },
    { name: '.data-table td', match: (s) => /\.data-table\s+td(?![\w.:-])/.test(s) },
    // (td:first-child / td:has(> .plan-editor) hold category names and the editor, not amounts, so they are excluded on purpose)
    { name: '.data-table td.col-date', match: (s) => /\.data-table\s+td(\.col-date|\.num)/.test(s) || /\.col-date/.test(s) },
  ];
  it('V12: every amount/date class has white-space: nowrap at its base rule (or via a global .num rule), and no media/container rule resets it', () => {
    const missingBase: string[] = [];
    const wrapOverride: string[] = [];
    for (const t of targets) {
      const own = rules.filter((r) => r.media === null && sels(r).some(t.match));
      const globalNum = t.name.includes('.data-table') ? [] : rules.filter((r) => r.media === null && GLOBAL_NUM(r));
      const base = declIn([...own, ...globalNum].filter((r) => decl(r, 'white-space') !== undefined), 'white-space');
      if (base !== 'nowrap') missingBase.push(t.name + ' (white-space: ' + (base ?? 'unset') + ')');
      for (const r of rules.filter((x) => x.media !== null && sels(x).some(t.match))) {
        const ws = decl(r, 'white-space');
        if (ws !== undefined && ws !== 'nowrap') {
          // .cat-amounts may wrap BETWEEN its spans, the spans themselves must stay nowrap
          const spansNowrap = t.name === '.cat-amounts' && declIn(rules.filter((x) => sels(x).includes('.cat-amounts span')), 'white-space') === 'nowrap';
          if (!spansNowrap) wrapOverride.push(t.name + ' in ' + r.media);
        }
      }
    }
    expect({ missingBase, wrapOverride }).toEqual({ missingBase: [], wrapOverride: [] });
  });

  it('V12 clipping: the Transactions amount column is not a fixed px width that cuts "−2 180.22 ₴" (table-layout: fixed + nowrap)', () => {
    // Cause: [aria-labelledby="tx-review"] .data-table th.num { width: 109px } (111px for tx-group-) under table-layout: fixed;
    // the nowrap cell (edit button + amount) is wider, so the text runs out of the cell and is cut by .data-table-wrap { overflow-x: auto }.
    const cols = rules.filter((r) => r.media === null && sels(r).some((s) => TX(s) && /th\.num/.test(s)) && decl(r, 'width') !== undefined);
    expect(cols.length).toBeGreaterThan(0);
    for (const r of cols) expect(decl(r, 'width')).not.toMatch(/^\d+(\.\d+)?px$/);
  });

  it('guard: V12 Transactions amount cells stay white-space: nowrap', () => {
    const nw = rules.filter((r) => r.media === null && sels(r).some((s) => TX(s) && /td\.num/.test(s)));
    expect(declIn(nw, 'white-space')).toBe('nowrap');
  });
});

describe('MF-38/T7a V13: Transactions tables on mobile', () => {
  it('V13: inside the mobile media query the first column (date) of the Transactions tables is sticky at left 0', () => {
    const sticky = rules.filter(
      (r) => r.media !== null && MOBILE.test(r.media) && sels(r).some((s) => TX(s) && /(td|th):first-child/.test(s)) && decl(r, 'position') === 'sticky',
    );
    expect(sticky.length).toBeGreaterThan(0);
    expect(declIn(sticky, 'left')).toMatch(/^0(px)?$/);
  });
});

describe('MF-38/T7a V14: Transactions inline category editor wears the kit look', () => {
  const editor = () => rules.filter((r) => r.media === null && sels(r).includes('.tx-editor'));
  it('V14: .tx-editor is a card: radius var(--r-card) (like .panel), a token background and a 1px token border', () => {
    expect(declIn(editor(), 'border-radius')).toBe('var(--r-card)');
    expect(declIn(editor(), 'background') ?? declIn(editor(), 'background-color')).toMatch(/^var\(--[\w-]+\)$/);
    expect(norm(declIn(editor(), 'border'))).toMatch(/^1px solid var\(--[\w-]+\)$/);
  });

  it('V14: "Change history" (.tx-history-title) is a heading: weight 600, body size from the --fs-scale calc, ink colour', () => {
    const h = rules.filter((r) => sels(r).includes('.tx-history-title'));
    expect(declIn(h, 'font-weight')).toBe('600');
    expect(norm(declIn(h, 'font-size'))).toBe('calc(var(--fs-body) * var(--fs-scale))');
    expect(declIn(h, 'color')).toBe('var(--ink)');
  });

  it('V14: the selected row (tr followed by tr.row-detail) has no brown (--accent) outline; it uses var(--row-editing-border)', () => {
    const sel = rules.filter((r) => sels(r).some((s) => /tr:has\(\+ tr\.row-detail\)/.test(s)) && /border/.test(r.body));
    expect(sel.length).toBeGreaterThan(0);
    for (const r of sel) {
      expect(r.body).not.toContain('var(--accent)');
      expect(r.body).toContain('var(--row-editing-border)');
    }
  });
});

describe('MF-38/T7a V15: editor at 390 stays inside its card', () => {
  const mob = (pred: (s: string) => boolean) => rules.filter((r) => r.media !== null && MOBILE.test(r.media) && sels(r).some(pred));
  const any = (pred: (s: string) => boolean) => rules.filter((r) => sels(r).some(pred));
  it('V15: the Category field is width-constrained: .field-box max-width 100% and the .select flex child has min-width 0', () => {
    expect(declIn(any((s) => s === '.tx-editor .field-box'), 'max-width')).toBe('100%');
    expect(declIn(any((s) => s === '.tx-editor .field-box .select'), 'min-width')).toMatch(/^0(px)?$/);
  });

  it('V15: the write-token row is deliberately its own full-width row (column) at 390, input shrinks, not wrapped under Save', () => {
    // Chosen: own full-width row. The kit stacks form fields full width on phones (.tx-editor .field-box is flex: 1 1 100% there),
    // so the token field + Keep button + note take the row below Save instead of wrapping by accident.
    const row = mob((s) => s === '.tx-editor .plan-editor-token');
    expect(declIn(row, 'flex-basis')).toBe('100%');
    expect(norm(declIn(row, 'grid-template-columns'))).toMatch(/^minmax\(0, 1fr\) auto$/);
    const input = mob((s) => /\.tx-editor \.plan-editor-token input/.test(s));
    expect(declIn(input, 'width')).toBe('100%');
    expect(declIn(input, 'min-width')).toMatch(/^0(px)?$/);
  });

  it('V15: at <640px the editor is pinned to the visible scroller: sticky left 0, width bounded by the scroller (cqi) on a container-type inline-size wrap', () => {
    const ed = mob((s) => s === '.tx-editor');
    expect(declIn(ed, 'position')).toBe('sticky');
    expect(declIn(ed, 'left')).toMatch(/^0(px)?$/);
    expect(declIn(ed, 'width')).toMatch(/100cqi/);
    const wrap = mob((s) => TX(s) && s.endsWith('.data-table-wrap'));
    expect(declIn(wrap, 'container-type')).toBe('inline-size');
  });

  it('V15: the history text (the empty-state note is a <p>, .tx-history p is white-space: pre) wraps inside the card at <640px', () => {
    const p = mob((s) => s === '.tx-editor .tx-history p');
    expect(declIn(p, 'white-space')).toBe('normal');
    expect(declIn(p, 'overflow-wrap')).toBe('anywhere');
    expect(declIn(p, 'min-width')).toMatch(/^0(px)?$/);
  });

  it('guard: V15 the chevron never shrinks away (.select-chevron flex: none)', () => {
    expect(declIn(any((s) => s === '.select-chevron'), 'flex')).toBe('none');
  });
});

describe('MF-38/T7a PLAN-STICKY: sticky first column on Plan', () => {
  const plan = (r: Rule, cell: string) => sels(r).some((s) => s.includes('[aria-labelledby="plan-ahead"]') && s.endsWith(cell + ':first-child'));
  it('PLAN-STICKY: the sticky cell has an opaque token background and a separating edge at every width (box-shadow, border-right or padding-right with a token)', () => {
    const td = rules.filter((r) => r.media === null && plan(r, 'td'));
    const bg = declIn(td, 'background') ?? '';
    expect(bg).toMatch(/var\(--[\w-]+\)/);
    expect(bg).not.toMatch(/transparent|inherit|none/);
    const edge = [decl(undefined, 'x'), ...td.map((r) => decl(r, 'box-shadow') ?? decl(r, 'border-right') ?? decl(r, 'padding-right'))].filter((v) => v !== undefined);
    expect(edge.some((v) => /var\(--/.test(v as string))).toBe(true);
  });

  it('guard: PLAN-STICKY MF-28 keeps position: sticky; left: 0 on the first column', () => {
    const s = rules.filter((r) => r.media === null && plan(r, 'td') && decl(r, 'position') === 'sticky');
    expect(s.length).toBeGreaterThan(0);
    expect(declIn(s, 'left')).toMatch(/^0(px)?$/);
  });
});

describe('MF-38/T7a review fixes', () => {
  const mobRules = rules.filter((r) => r.media !== null && MOBILE.test(r.media));
  it('R1: the mobile .tx-editor .tx-history-line rule does not declare grid-template-columns (it would beat the 2-column phone rule)', () => {
    const r = mobRules.filter((x) => sels(x).some((s) => s === '.tx-editor .tx-history-line'));
    expect(r.length).toBeGreaterThan(0);
    expect(declIn(r, 'grid-template-columns')).toBeUndefined();
  });

  it('R2: the mobile sticky first-column td selectors on Transactions exclude the editor detail row', () => {
    const tds = mobRules.flatMap((x) => sels(x)).filter((s) => TX(s) && /td:first-child$/.test(s));
    expect(tds.length).toBeGreaterThan(0);
    for (const s of tds) expect(s).toContain('tr:not(.row-detail)');
  });
});
