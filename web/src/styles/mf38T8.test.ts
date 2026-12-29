import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-38/T8 red tests, CSS and source rows. jsdom does not lay out, so app.css and the tsx files are read as text.
// Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/\s+/g, ' ');
const src = (p: string): string => readFileSync('src/' + p, 'utf8');

type Rule = { selectors: string[]; body: string };
const rules: Rule[] = [];
for (const m of appCss.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
  rules.push({ selectors: m[1].split(',').map((s) => s.trim()), body: m[2].trim() });
}
const rulesFor = (selector: string): Rule[] => rules.filter((r) => r.selectors.includes(selector));
const decl = (selector: string, prop: string): string | undefined => {
  let v: string | undefined;
  for (const r of rulesFor(selector)) {
    const m = r.body.match(new RegExp('(?:^|;)\\s*' + prop + ':\\s*([^;]+)'));
    if (m) v = m[1].trim();
  }
  return v;
};

describe('C7: the Select trigger keeps a focus-visible rule that does not remove the outline', () => {
  it('C7: no .select-trigger:focus-visible rule sets outline none or 0', () => {
    const rs = rulesFor('.select-trigger:focus-visible');
    expect(rs.length, 'a rule for .select-trigger:focus-visible stays').toBeGreaterThan(0);
    for (const r of rs) expect(r.body).not.toMatch(/outline:\s*(none|0)\b/);
  });
});

describe('C5, C23, V4: one global focus ring, no bare outline none/0', () => {
  it('C5: the global :focus-visible rule exists with a 2px accent outline and 2px offset', () => {
    const body = rulesFor(':focus-visible').map((r) => r.body).join(';');
    expect(body).toMatch(/outline:\s*2px solid var\(--accent\)/);
    expect(body).toMatch(/outline-offset:\s*2px/);
  });

  it('C23: app.css has 0 outline none/0 declarations outside :focus:not(:focus-visible)', () => {
    const bad = rules
      .filter((r) => /outline:\s*(none|0)\b/.test(r.body))
      .filter((r) => !r.selectors.every((s) => s.endsWith(':focus:not(:focus-visible)')))
      .map((r) => r.selectors.join(', '));
    expect(bad).toEqual([]);
  });
});

describe('one focus sign on a bordered field box', () => {
  it.each([
    ['.tx-toolbar .field-box', ':focus-visible'],
    ['.tx-editor .field-box', '.select-trigger:focus-visible'],
  ])('%s: the box border turns accent and the control inside draws no ring', (box, control) => {
    expect(decl(box + ':focus-within', 'border-color')).toBe('var(--accent)');
    expect(decl(box + ' ' + control, 'outline-color')).toBe('transparent');
  });

  it('the reason field keeps its own ring: its box has no border to show the focus', () => {
    expect(decl('.tx-editor .tx-mark label', 'border')).toBe('0');
    expect(rules.filter((r) => /outline-color:\s*transparent/.test(r.body)).flatMap((r) => r.selectors)).toEqual([
      '.tx-toolbar .field-box :focus-visible',
      '.tx-editor .field-box .select-trigger:focus-visible',
    ]);
  });
});

const OLD_INPUTS = [
  '.tx-toolbar input',
  '.add-category-panel input[type="text"]',
  '.cat-rename-input',
  '.sub-rename-input',
  '.add-sub-input',
  '.plan-editor-amount input',
  '.al-amount input',
];

describe('C4, C13, V28, V6, V2: one .field class', () => {
  it('V2: .field and .select-trigger share the same height value', () => {
    const h = decl('.field', 'height');
    expect(h, '.field sets a height').toBeDefined();
    expect(h).toBe(decl('.select-trigger', 'height'));
  });

  it('V6: .field and .select-trigger share the same font-size value', () => {
    const f = decl('.field', 'font-size');
    expect(f, '.field sets a font-size').toBeDefined();
    expect(f).toBe(decl('.select-trigger', 'font-size'));
  });

  it('C13: .field sets a radius token and a border', () => {
    expect(decl('.field', 'border-radius') ?? '').toMatch(/var\(--r-/);
    expect(decl('.field', 'border') ?? decl('.field', 'border-color') ?? '').not.toBe('');
  });

  it.each(OLD_INPUTS)('C4: %s no longer sets its own font-size, radius or height', (sel) => {
    const rs = rulesFor(sel);
    expect(rs.length, sel + ' still has a rule (or is removed with the class)').toBeGreaterThan(0);
    for (const r of rs) expect(r.body).not.toMatch(/(?:^|;)\s*(font-size|border-radius|height):/);
  });
});

describe('V3, C3: the search cancel button is hidden', () => {
  it('V3: ::-webkit-search-cancel-button has appearance none', () => {
    const body = rules
      .filter((r) => r.selectors.some((s) => s.includes('::-webkit-search-cancel-button')))
      .map((r) => r.body)
      .join(';');
    expect(body).toMatch(/appearance:\s*none/);
  });
});

describe('V5, C2: the native colour input has a round swatch', () => {
  it('V5: ::-webkit-color-swatch has radius 50% and no border', () => {
    const body = rules
      .filter((r) => r.selectors.some((s) => s.endsWith('::-webkit-color-swatch')))
      .map((r) => r.body)
      .join(';');
    expect(body).toMatch(/border-radius:\s*50%/);
    expect(body).toMatch(/border:\s*(0|none)\b/);
  });
});

describe('V19: the colour popover takes the kit popover look', () => {
  it('V19: .color-popover uses a radius token and the popover shadow token only', () => {
    expect(decl('.color-popover', 'border-radius') ?? '').toMatch(/^var\(--r-(card|row)\)$/);
    expect(decl('.color-popover', 'box-shadow') ?? '').toMatch(/^0\s+\d+px\s+\d+px\s+var\(--shadow-popover\)$/);
    expect(decl('.color-popover', 'background') ?? '').toMatch(/var\(--popover-bg\)/);
  });
});

describe('V30: no ring around category dots', () => {
  it.each(['.color-dot'])('V30: %s has no box-shadow ring and no border', (sel) => {
    const body = rulesFor(sel).map((r) => r.body).join(';');
    expect(body.length).toBeGreaterThan(0);
    expect(body).not.toMatch(/box-shadow:\s*0 0 0/);
    expect(body).not.toMatch(/(?:^|;)\s*border(?:-(?!radius)[a-z]+)?:\s*(?!0\b|none)/);
  });

  it('V30: the --shadow-color-dot-ring token is no longer used by any rule', () => {
    expect(rules.filter((r) => r.body.includes('--shadow-color-dot-ring') && !r.selectors.some((s) => s === ':root' || s.startsWith('[data-theme'))).length).toBe(0);
  });
});

const OLD_CHIPS = ['mcc-chip', 'cchip', 'cchip-over', 'cchip-paid', 'cchip-none', 'months-chip', 'count-pill', 'lock-pill'];

describe('C12: one .chip with variants', () => {
  it('C12: app.css has a .chip rule and none of the old chip classes', () => {
    expect(rulesFor('.chip').length).toBeGreaterThan(0);
    const left = OLD_CHIPS.filter((c) => new RegExp('\\.' + c + '(?![\\w-])').test(appCss));
    expect(left).toEqual([]);
  });

  it('C12: no tsx file uses an old chip class', () => {
    const files = ['screens/Transactions.tsx', 'screens/Months.tsx', 'screens/cyclePanels.tsx', 'screens/Plan.tsx', 'screens/Categories.tsx', 'screens/ThisCycle.tsx', 'screens/ComingUp.tsx'];
    const used = files.flatMap((f) => OLD_CHIPS.filter((c) => new RegExp("['\" ]" + c + "(?![\\w-])").test(src(f))).map((c) => f + ':' + c));
    expect(used).toEqual([]);
  });
});

describe('O3: a long subcategory name in the Plan table is clipped with an ellipsis', () => {
  const sel = '.card-rows .data-table tr.plan-sub td:first-child';
  const body = () => rulesFor(sel).map((r) => r.body).join(';');

  it('O3: the first cell of a plan-sub row has overflow hidden, text-overflow ellipsis, white-space nowrap', () => {
    expect(body()).toMatch(/overflow:\s*hidden/);
    expect(body()).toMatch(/text-overflow:\s*ellipsis/);
    expect(body()).toMatch(/white-space:\s*nowrap/);
  });

  it('O3: that cell keeps a gap token on the right before the first month column', () => {
    expect(body()).toMatch(/padding-right:\s*var\(--s\d\)|padding:\s*[^;]*var\(--s\d\)\s+var\(--s\d\)\s+var\(--s\d\)\s+var\(--s\d\)/);
  });
});

describe('O1: segmented scope labels never wrap', () => {
  it('O1: .segmented labels have white-space nowrap', () => {
    const body = rules
      .filter((r) => r.selectors.some((s) => s === '.segmented' || s.startsWith('.segmented ') || s.startsWith('.segmented>') || s.startsWith('.segmented-')))
      .map((r) => r.body)
      .join(';');
    expect(body).toMatch(/white-space:\s*nowrap/);
  });
});

describe('C22: glyphs become the svg chevron/arrow', () => {
  it.each(['screens/Plan.tsx', 'screens/TransactionEditor.tsx', 'screens/Transactions.tsx'])('C22: %s has 0 of the glyphs ▾ ▸ › →', (f) => {
    expect((src(f).match(/[▾▸›→]/g) ?? []).length).toBe(0);
  });
});
