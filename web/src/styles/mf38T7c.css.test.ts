import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync, readdirSync } from 'node:fs';

// MF-38/T7c (red): audit leftovers and Kit gaps, CSS and source scans. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');
const src = appCss.replace(/\/\*[\s\S]*?\*\//g, ' ');
const norm = (s: string): string => s.replace(/\s+/g, ' ').trim();

type Decl = { media: string | null; selector: string; prop: string; value: string };
function parseDecls(css: string): Decl[] {
  const out: Decl[] = [];
  const stack: string[] = [];
  let buf = '';
  for (const ch of css) {
    if (ch === '{') { stack.push(norm(buf)); buf = ''; }
    else if (ch === '}') {
      const head = stack[stack.length - 1];
      if (buf.trim() && head !== undefined && !head.startsWith('@')) {
        const media = stack.length > 1 ? stack[0] : null;
        for (const d of buf.split(';')) {
          const i = d.indexOf(':');
          if (i < 0) continue;
          for (const sel of head.split(',')) out.push({ media, selector: norm(sel), prop: d.slice(0, i).trim(), value: norm(d.slice(i + 1)) });
        }
      }
      buf = ''; stack.pop();
    } else buf += ch;
  }
  return out;
}
const decls = parseDecls(src);
const sourceFiles = (dir: string): string[] =>
  (readdirSync(dir, { withFileTypes: true }) as { name: string; isDirectory(): boolean }[]).flatMap((e) =>
    e.isDirectory() ? sourceFiles(dir + '/' + e.name) : /\.tsx$/.test(e.name) && !/\.test\./.test(e.name) ? [dir + '/' + e.name] : []);
const tsx = sourceFiles('src').map((f) => ({ f, text: readFileSync(f, 'utf8') as string }));

describe('V9: disabled buttons use no opacity', () => {
  it('V9: no :disabled rule sets opacity', () => {
    const bad = decls.filter((d) => /:disabled/.test(d.selector) && d.prop === 'opacity').map((d) => d.selector + ' ' + d.value);
    expect(bad).toEqual([]);
  });
  it('V9: .btn:disabled is a muted fill and muted ink from tokens', () => {
    const d = decls.filter((x) => x.selector === '.btn:disabled');
    expect(d.find((x) => x.prop === 'background')?.value ?? '').toMatch(/^var\(--[a-z0-9-]+\)$/);
    expect(d.find((x) => x.prop === 'color')?.value ?? '').toBe('var(--btn-disabled-ink)');
  });
});

describe('C9: Plan add-line buttons use the kit button classes', () => {
  it('C9: app.css has no .al-open, .al-save, .al-cancel or .icon-btn rule', () => {
    const left = Array.from(new Set(decls.map((d) => d.selector).filter((s) => /\.(al-open|al-save|al-cancel|icon-btn)\b/.test(s))));
    expect(left).toEqual([]);
  });
  it('C9: no component uses the class al-open, al-save, al-cancel or icon-btn', () => {
    const bad = tsx.filter((t) => /(al-open|al-save|al-cancel|icon-btn)/.test(t.text)).map((t) => t.f);
    expect(bad).toEqual([]);
  });
});

describe('C12: one chip padding', () => {
  it('C12: every .chip* rule that sets padding sets the same value, and .chip itself sets it', () => {
    const pads = decls.filter((d) => /^\.chip(-[a-z-]+)?$/.test(d.selector.split(' ').pop() ?? '') && d.prop === 'padding');
    expect(Array.from(new Set(pads.map((p) => p.value))).length).toBe(1);
    expect(pads.some((p) => p.selector === '.chip')).toBe(true);
  });
});

describe('C13: one text/number input padding', () => {
  it('C13: all input rules that set padding set the same value', () => {
    const pads = decls.filter((d) => d.prop === 'padding' && /(\binput\b|\.field\b)/.test(d.selector) && !/(color|search|checkbox|radio|::|\.tx-toolbar)/.test(d.selector));
    expect(Array.from(new Set(pads.map((p) => p.value))).sort()).toHaveLength(1);
  });
});

describe('C22: inline svg goes through the icon set', () => {
  it.each(['src/screens/Plan.tsx', 'src/screens/Categories.tsx', 'src/screens/Transactions.tsx', 'src/shell/ThemeToggle.tsx', 'src/components/Select.tsx'])('C22: %s has no inline <svg>', (f) => {
    expect(readFileSync(f, 'utf8')).not.toMatch(/<svg\b/);
  });
});

describe('item 5: one definition of .btn-ghost and .btn-icon', () => {
  it('.btn-ghost is a single top-level rule', () => {
    expect(src.match(/(^|\})\s*\.btn-ghost\s*\{/g)?.length).toBe(1);
  });
  it('.btn-icon is a single top-level rule', () => {
    expect(src.match(/(^|\})\s*\.btn-icon\s*\{/g)?.length).toBe(1);
  });
});

describe('Kit gaps, CSS', () => {
  it('6a: an accent count badge variant .chip-count-accent uses accent tokens', () => {
    const d = decls.filter((x) => x.selector === '.chip-count-accent' || x.selector === '.chip-count.chip-count-accent');
    expect(d.find((x) => x.prop === 'background')?.value ?? '').toMatch(/var\(--accent/);
  });
  it('6b: .field-suffix wraps an input with a suffix label', () => {
    expect(decls.some((d) => d.selector === '.field-suffix')).toBe(true);
    expect(decls.some((d) => /^\.field-suffix .field-suffix-unit$|^\.field-suffix-unit$/.test(d.selector))).toBe(true);
  });
  it('6c: the kit modal has .modal and .modal-backdrop rules', () => {
    expect(decls.some((d) => d.selector === '.modal')).toBe(true);
    expect(decls.some((d) => d.selector === '.modal-backdrop')).toBe(true);
  });
  it('6d: the toast has a .toast rule', () => {
    expect(decls.some((d) => d.selector === '.toast')).toBe(true);
  });
  it('6e: a selected table row has a .data-table tr.is-selected rule with a token fill', () => {
    const d = decls.find((x) => /tr\.is-selected$/.test(x.selector) && x.prop === 'background');
    expect(d?.value ?? '').toMatch(/var\(--/);
  });
});
