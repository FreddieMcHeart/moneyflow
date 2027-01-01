import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-29/T4 (red): This cycle against its new anchor (t4-design.md decisions 1-8, CSS and tokens). jsdom does not apply stylesheets, so the CSS text is read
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

const canon = (s: string | undefined): string | undefined => s?.toLowerCase().replace(/\s+/g, '').replace(/(^|[^0-9])0\./g, '$1.');
const exact = (sel: string, media: 'none' | 'phone' = 'none'): Rule[] =>
  RULES.filter((r) => r.selector === sel && (media === 'none' ? r.media === null : r.media !== null && PHONE.test(r.media)));
const themed = (re: RegExp): string[] => RULES.filter((r) => /data-theme=/.test(r.selector) && re.test(r.selector)).map((r) => r.selector);


const lines = appCss.split('\n');

// ---- contrast helpers (AA wins over the anchor: all 4 cards x 2 themes pass with the anchor values, computed 2026-12-11)
const lum = (hex: string): number => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)));
  return 0.2126 * c[0]! + 0.7152 * c[1]! + 0.0722 * c[2]!;
};
const mix = (fg: string, bg: string, a: number): string =>
  '#' + [1, 3, 5].map((i) => Math.round(parseInt(fg.slice(i, i + 2), 16) * a + parseInt(bg.slice(i, i + 2), 16) * (1 - a)).toString(16).padStart(2, '0')).join('');
const ratio = (a: string | undefined, b: string | undefined): number => {
  if (!a || !b || !/^#[0-9a-f]{6}$/i.test(a) || !/^#[0-9a-f]{6}$/i.test(b)) return NaN;
  const x = lum(a);
  const y = lum(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
};

const CARDS = ['income', 'plan', 'spent', 'left'] as const;
const CARD_TOKENS: Record<(typeof CARDS)[number], { light: [string, string, string]; dark: [string, string, string] }> = {
  income: { light: ['#f7c3aa', '#2b1a12', '#8d4b2d'], dark: ['#47291c', '#fbdccc', '#f5a684'] },
  plan: { light: ['#f7e082', '#2b230a', '#856717'], dark: ['#46341a', '#f8e2a4', '#f0c35c'] },
  spent: { light: ['#f7bce4', '#2b1323', '#873b6e'], dark: ['#45223a', '#f8d2ec', '#ec98cf'] },
  left: { light: ['#a4cdfb', '#0f2238', '#2d5c91'], dark: ['#1b314b', '#d2e6fd', '#89bdf7'] },
};

describe('MF-29/T4 D1: stat card tokens (decision 1)', () => {
  for (const theme of ['light', 'dark'] as const) {
    const tok = theme === 'light' ? lightTok : darkTok;
    it.each(CARDS.flatMap((k) => (['bg', 'ink', 'icon'] as const).map((p, i) => [k, p, CARD_TOKENS[k][theme][i]!] as const)))(
      theme + ': --card-%s-%s is %s',
      (k, p, v) => {
        expect(canon(tok.get('--card-' + k + '-' + p)), '--card-' + k + '-' + p + ' in ' + theme).toBe(canon(v));
      },
    );
  }

  it('the card tokens keep one name set in both blocks (value-only theming)', () => {
    const names = CARDS.flatMap((k) => ['bg', 'ink', 'icon'].map((p) => '--card-' + k + '-' + p));
    const missing = names.filter((n) => !lightTok.has(n) || !darkTok.has(n));
    expect(missing, 'missing: ' + missing.join(', ')).toEqual([]);
  });

  it('AA: label (ink at .78), caption (ink at .74) reach 4.5:1 and the icon 3:1 on every card, both themes', () => {
    const bad: string[] = [];
    for (const [theme, tok] of [['light', lightTok], ['dark', darkTok]] as const) {
      for (const k of CARDS) {
        const bg = tok.get('--card-' + k + '-bg');
        const ink = tok.get('--card-' + k + '-ink');
        const icon = tok.get('--card-' + k + '-icon');
        const lab = ink && bg && /^#/.test(ink) && /^#/.test(bg) ? mix(ink, bg, 0.78) : undefined;
        const cap = ink && bg && /^#/.test(ink) && /^#/.test(bg) ? mix(ink, bg, 0.74) : undefined;
        if (!(ratio(lab, bg) >= 4.5)) bad.push(theme + ' ' + k + ' label');
        if (!(ratio(cap, bg) >= 4.5)) bad.push(theme + ' ' + k + ' caption');
        if (!(ratio(icon, bg) >= 3)) bad.push(theme + ' ' + k + ' icon');
      }
    }
    expect(bad).toEqual([]);
  });

  it('--stat-icon-* and --stat-ink-soft are deleted from both token blocks and from app.css (nothing uses them after T4)', () => {
    const names = ['--stat-ink-soft', ...CARDS.flatMap((k) => ['ink', 'bg'].map((p) => '--stat-icon-' + (k === 'plan' ? 'planned' : k) + '-' + p))];
    const left = names.filter((n) => lightTok.has(n) || darkTok.has(n) || appCss.includes(n));
    expect(left, 'still present: ' + left.join(', ')).toEqual([]);
  });

  it('--r-bar is 2px in :root and not redeclared in dark', () => {
    expect(lightTok.get('--r-bar')).toBe('2px');
    expect(darkTok.has('--r-bar')).toBe(false);
  });
});

describe('MF-29/T4 D1: stat card CSS (decision 1)', () => {
  it.each(CARDS)('.stat-%s takes background and ink from its card tokens', (k) => {
    const r = exact('.stat-' + k);
    expect(last(r, 'background', 'background-color')).toBe('var(--card-' + k + '-bg)');
    expect(last(r, 'color')).toBe('var(--card-' + k + '-ink)');
  });

  it.each(CARDS)('the icon of .stat-%s is its --card-*-icon token, set by a rule that names no theme', (k) => {
    const hit = RULES.filter((r) => r.decls.get('color') === 'var(--card-' + k + '-icon)' && !/data-theme=/.test(r.selector));
    expect(hit.length, 'no theme-free rule sets color: var(--card-' + k + '-icon)').toBeGreaterThan(0);
  });

  it('no rule puts a box or background behind a stat card icon', () => {
    const boxed = RULES.filter(
      (r) => /scard/.test(r.selector) && /svg|icon/.test(r.selector) && ['background', 'background-color'].some((p) => {
        const v = r.decls.get(p);
        return v !== undefined && !/^(none|transparent)$/.test(v);
      }),
    ).map((r) => r.selector);
    expect(boxed).toEqual([]);
  });

  it('.stat-card: no border, radius var(--r-card), padding 15px, min-height 126px', () => {
    const r = exact('.stat-card');
    expect(['none', '0', '0 none']).toContain(last(r, 'border') ?? last(r, 'border-width') ?? '(set)');
    expect(last(r, 'border-radius')).toBe('var(--r-card)');
    expect(last(r, 'padding')).toBe('15px');
    expect(last(r, 'min-height')).toBe('126px');
  });

  it('.scard-lab: 10px / 500 / uppercase / .06em / opacity .78', () => {
    const r = exact('.scard-lab');
    expect(last(r, 'font-size')).toBe('calc(var(--fs-eyebrow) * var(--fs-scale))');
    expect(last(r, 'font-weight')).toBe('500');
    expect(last(r, 'text-transform')).toBe('uppercase');
    expect(canon(last(r, 'letter-spacing'))).toBe(canon('0.06em'));
    expect(canon(last(r, 'opacity'))).toBe(canon('0.78'));
  });

  it('.scard-big: min(25px, the cqi formula), weight 500, -0.03em, margin-top auto (MF-29/T6 pass 3: figure block pinned to the card bottom; was 14px)', () => {
    const r = exact('.scard-big');
    expect(canon(last(r, 'font-size'))).toBe(canon('min(var(--fs-stat), calc(100cqi / (var(--chars, 15) * 0.6)))'));
    expect(last(r, 'font-weight')).toBe('500');
    expect(canon(last(r, 'letter-spacing'))).toBe(canon('-0.03em'));
    expect(last(r, 'margin-top') ?? last(r, 'margin')).toMatch(/^(auto|auto 0 0)$/);
  });

  it('.scard-cap: 11px, line-height 1.35, opacity .74', () => {
    const r = exact('.scard-cap');
    expect(last(r, 'font-size')).toBe('calc(var(--fs-small) * var(--fs-scale))');
    expect(last(r, 'line-height')).toBe('1.35');
    expect(canon(last(r, 'opacity'))).toBe(canon('0.74'));
  });

  it('every [data-theme] .stat-card* / .stat-income|plan|spent|left rule is gone from app.css', () => {
    expect(themed(/\.stat-card|\.stat-(income|plan|spent|left)\b/)).toEqual([]);
  });

  it('[data-theme] lines in app.css go DOWN from 55 dark / 19 light (T4 rule over all)', () => {
    const dark = lines.filter((l) => l.includes('[data-theme="dark"]')).length;
    const light = lines.filter((l) => l.includes('[data-theme="light"]')).length;
    expect({ dark: dark < 55, light: light < 19, counts: { dark, light } }).toEqual({ dark: true, light: true, counts: { dark, light } });
  });

  it('the mobile stat card keeps min-height 118px and takes radius var(--r-card)', () => {
    const r = RULES.filter((x) => x.selector === '.cycle[data-layout] .stat-card' && x.media !== null && PHONE.test(x.media));
    expect(last(r, 'min-height')).toBe('118px');
    expect(last(r, 'border-radius')).toBe('var(--r-card)');
  });
});

describe('MF-29/T4 D8: the "a day" caption (decision 2)', () => {
  it('.scard-cap is white-space: nowrap outside the mobile layout', () => {
    const r = RULES.filter((x) => x.media === null && /\.scard-cap$/.test(x.selector) && !/data-layout/.test(x.selector));
    expect(last(r, 'white-space')).toBe('nowrap');
  });
});

describe('MF-29/T4 D2: bars (decision 3)', () => {
  it('.bar is 4px high, radius var(--r-bar) or 2px, on var(--track-bg)', () => {
    const r = exact('.bar');
    expect(last(r, 'height')).toBe('4px');
    expect(['var(--r-bar)', '2px']).toContain(last(r, 'border-radius'));
    expect(last(r, 'background')).toBe('var(--track-bg)');
  });

  it('the fill is var(--cat) with var(--fill-strong) as the fallback, from a rule that names no theme', () => {
    expect(last(exact('.bar i'), 'background')).toBe('var(--cat, var(--fill-strong))');
  });

  it('no category-row rule overrides the 4px height outside the phone layout (.cat .bar was 6px)', () => {
    const heights = RULES.filter((r) => r.media === null && /\.cat(\.sub)? \.bar$/.test(r.selector)).map((r) => r.decls.get('height')).filter((h) => h !== undefined);
    expect(heights.filter((h) => h !== '4px')).toEqual([]);
  });

  // MF-32 spec section 6 rule 4 (Fork 1, operator 2026-12-16): the over-plan bar is base then over shade, with today's tokens as fallbacks.
  it('.bar i.o is the MF-32 base-then-over gradient and no [data-theme] rule styles .bar (guard: the dark rules 501/532/533 move into the base rules)', () => {
    expect(last(exact('.bar i.o'), 'background')).toBe('linear-gradient(to right, var(--cat, var(--fill-strong)) var(--keep), var(--cat-over, var(--over)) var(--keep))');
    expect(themed(/\.bar\b/)).toEqual([]);
  });
});

describe('MF-29/T4 D6: donut legend (decision 4)', () => {
  it('.legend is a flex column with gap 8px', () => {
    const r = exact('.legend');
    expect(last(r, 'display')).toBe('flex');
    expect(last(r, 'flex-direction')).toBe('column');
    expect(last(r, 'gap')).toBe('8px');
  });

  it('.leg is a card row: padding 10px 12px, radius var(--r-row), var(--inner-bg), 1px var(--row-border), 12.5px; grid columns kept', () => {
    const r = exact('.leg');
    expect(last(r, 'padding')).toBe('10px 12px');
    expect(last(r, 'border-radius')).toBe('var(--r-row)');
    expect(last(r, 'background')).toBe('var(--inner-bg)');
    expect(last(r, 'border')).toBe('1px solid var(--row-border)');
    expect(last(r, 'font-size')).toBe('calc(var(--fs-body) * var(--fs-scale))');
    expect(last(r, 'grid-template-columns')).toBe('7px 1fr auto auto'); // MF-29/T6 pass 3 (anchor legend row); was 14px 1fr auto 44px
  });

  it('no .leg rule sets a border-bottom (the salmon divider and the :last-child reset are gone), and none names a theme', () => {
    const legs = RULES.filter((r) => /(^|[\s.])leg(:last-child)?$/.test(r.selector.replace(/\[[^\]]*\]\s*/g, '')));
    expect(legs.filter((r) => r.decls.has('border-bottom')).map((r) => r.selector)).toEqual([]);
    expect(themed(/\.leg\b/)).toEqual([]);
  });
});

describe('MF-29/T4 D7: category stripe group (decision 5)', () => {
  const groupRules = RULES.filter((r) => r.media === null && /\.cat-group/.test(r.selector));
  const own = RULES.filter((r) => r.media === null && r.selector === '.cat-group');

  it('.cat-group: 3px var(--cat) stripe layer over the row colour, 1px var(--row-border) elsewhere, radius var(--r-row), var(--row), overflow hidden', () => {
    expect(last(own, 'border-left')).toBe('0');
    expect(last(own, 'border') ?? last(own, 'border-top')).toBe('1px solid var(--row-border)');
    expect(last(own, 'border-radius')).toBe('var(--r-row)');
    expect(last(own, 'background')).toBe('linear-gradient(var(--cat), var(--cat)) 0 0 / 3px 100% no-repeat border-box, var(--row)');
    expect(last(own, 'overflow')).toBe('hidden');
  });

  it('groups are 10px apart (margin on .cat-group, or a 10px gap on the list)', () => {
    const margin = groupRules.some((r) => ['margin-top', 'margin-bottom'].some((p) => r.decls.get(p) === '10px'));
    const gap = RULES.some((r) => r.media === null && /row-list|cat-groups/.test(r.selector) && /^(flex|grid)$/.test(r.decls.get('display') ?? '') && ['gap', 'row-gap'].some((p) => r.decls.get(p) === '10px'));
    expect({ margin, gap, either: margin || gap }.either).toBe(true);
  });

  it('inside a group the category row pads 11px 13px 10px, a sub row pads 9px 13px 9px 26px with a 1px var(--row-border) top border', () => {
    expect(groupRules.some((r) => r.decls.get('padding') === '11px 13px 10px'), 'category row padding').toBe(true);
    const sub = groupRules.filter((r) => r.decls.get('padding') === '9px 13px 9px 26px');
    expect(sub.length, 'sub row padding').toBeGreaterThan(0);
    expect(sub.some((r) => r.decls.get('border-top') === '1px solid var(--row-border)'), 'sub row border-top').toBe(true);
  });

  it('the dark .row.cat card rules (the :has() notches) and the light 4px .row.cat-stripe border are gone', () => {
    expect(themed(/\.row\.cat/)).toEqual([]);
    const stripe4 = RULES.filter((r) => r.media === null && /^\.row\.cat(-stripe)?$/.test(r.selector.replace(/^\[[^\]]*\]\s*/, '')) && /^4px/.test(r.decls.get('border-left') ?? ''));
    expect(stripe4.map((r) => r.selector)).toEqual([]);
  });
});

describe('MF-29/T4 V13: MCC chip (decision 6)', () => {
  const chip = exact('.chip-mcc');

  it('.chip-mcc is a global rule: 10px, pill, background var(--chip-bg)', () => {
    expect(last(chip, 'font-size')).toBe('calc(var(--fs-eyebrow) * var(--fs-scale))');
    expect(last(chip, 'border-radius')).toBe('var(--r-pill)');
    expect(last(chip, 'background')).toBe('var(--chip-bg)');
  });

  it('its text colour is var(--ink-3) or var(--ink-2) and passes 4.5:1 on var(--chip-bg) in light and dark', () => {
    const c = last(chip, 'color');
    expect(['var(--ink-3)', 'var(--ink-2)']).toContain(c);
    const tok = c === 'var(--ink-2)' ? '--ink-2' : '--ink-3';
    expect(ratio(lightTok.get(tok), lightTok.get('--chip-bg')), 'light').toBeGreaterThanOrEqual(4.5);
    expect(ratio(darkTok.get(tok), darkTok.get('--chip-bg')), 'dark').toBeGreaterThanOrEqual(4.5);
  });

  it('no .chip-mcc rule names a theme', () => {
    expect(themed(/\.chip-mcc/)).toEqual([]);
  });

  it('.mcc-none has no rule left (To review was its only user, checked with grep over web/src 2026-12-11)', () => {
    expect(RULES.filter((r) => /\.mcc-none/.test(r.selector)).map((r) => r.selector)).toEqual([]);
  });
});

describe('MF-29/T4 V10: panel title (decision 7)', () => {
  it('This cycle panel titles are 14px / 500 (rule .panel h2 or .ph h2, no theme)', () => {
    const r = RULES.filter((x) => x.media === null && ['.panel h2', '.ph h2', '.panel .ph h2'].includes(x.selector));
    const size = last(r, 'font-size');
    expect(size === 'calc(14px * var(--fs-scale))' || (size === 'calc(var(--fs-h2) * var(--fs-scale))' && lightTok.get('--fs-h2') === '14px' && darkTok.get('--fs-h2') === undefined), 'font-size ' + size).toBe(true);
    expect(last(r, 'font-weight')).toBe('500');
  });
});
