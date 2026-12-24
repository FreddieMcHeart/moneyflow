import { afterAll, beforeAll, describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-51/T1: jsdom applies no layout, so app.css is read as text. To accept any selector that matches the described element,
// every rule is matched against a model of the Plan table and cascaded by specificity and source order.
const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

type Rule = { media: string[]; selector: string; body: string };

function parse(text: string, media: string[] = []): Rule[] {
  const out: Rule[] = [];
  let i = 0;
  while (i < text.length) {
    const open = text.indexOf('{', i);
    if (open < 0) break;
    const head = text.slice(i, open).replace(/^[\s\S]*;/, '').trim();
    let depth = 0;
    let end = open;
    for (; end < text.length; end++) {
      if (text[end] === '{') depth++;
      else if (text[end] === '}' && --depth === 0) break;
    }
    const body = text.slice(open + 1, end);
    if (head.startsWith('@media') || head.startsWith('@supports')) out.push(...parse(body, [...media, head]));
    else if (!head.startsWith('@')) for (const s of splitTop(head)) out.push({ media, selector: s.trim(), body });
    i = end + 1;
  }
  return out;
}

function splitTop(s: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let from = 0;
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '(') depth++;
    else if (s[i] === ')') depth--;
    else if (s[i] === ',' && depth === 0) {
      out.push(s.slice(from, i));
      from = i + 1;
    }
  }
  out.push(s.slice(from));
  return out;
}

// ids * 10000 + classes, attributes and pseudo-classes * 100 + types
function specificity(sel: string): number {
  let rest = sel;
  let total = 0;
  const fn = /:(not|is|has|where)\(/;
  for (let m = fn.exec(rest); m; m = fn.exec(rest)) {
    let depth = 1;
    let j = m.index + m[0].length;
    for (; j < rest.length && depth > 0; j++) depth += rest[j] === '(' ? 1 : rest[j] === ')' ? -1 : 0;
    const inner = rest.slice(m.index + m[0].length, j - 1);
    if (m[1] !== 'where') total += Math.max(...splitTop(inner).map(specificity));
    rest = rest.slice(0, m.index) + ' ' + rest.slice(j);
  }
  const count = (re: RegExp) => {
    const n = rest.match(re)?.length ?? 0;
    rest = rest.replace(re, ' ');
    return n;
  };
  total += 100 * count(/\[[^\]]*\]/g);
  total += count(/::[\w-]+/g);
  total += 10000 * count(/#[\w-]+/g);
  total += 100 * count(/\.[\w-]+|:[\w-]+(\([^)]*\))?/g);
  total += count(/(^|[\s>+~])[a-z][\w-]*/gi);
  return total;
}

const SIDES = ['top', 'right', 'bottom', 'left'];
const four = (v: string): string[] => {
  const p = v.match(/(?:[\w-]+\((?:[^()]|\([^()]*\))*\)|[^\s])+/g) ?? [v];
  return [p[0]!, p[1] ?? p[0]!, p[2] ?? p[0]!, p[3] ?? p[1] ?? p[0]!];
};

function expand(prop: string, value: string): [string, string][] {
  if (prop === 'border') return SIDES.map((s) => ['border-' + s, value]);
  if (prop === 'border-width' || prop === 'border-style') {
    return SIDES.flatMap((s, i) => (/^(0|none)$/.test(four(value)[i]!) ? [['border-' + s, '0'] as [string, string]] : []));
  }
  const side = /^border-(top|right|bottom|left)-(width|style)$/.exec(prop);
  if (side) return /^(0|none)$/.test(value) ? [['border-' + side[1], '0']] : [];
  if (prop === 'background-color') return [['background', value]];
  if (prop === 'padding' || prop === 'margin') return four(value).map((v, i) => [prop + '-' + SIDES[i], v]);
  if (prop === 'margin-inline-end') return [['margin-right', value]];
  return [[prop, value]];
}

const RULES = parse(css);
const PHONE = /max-width:\s*639px/;

function style(el: Element, phone = false): Record<string, string> {
  const hits = RULES.map((r, order) => ({ r, order }))
    .filter(({ r }) => r.media.every((m) => m.startsWith('@supports') || (phone ? PHONE.test(m) : /min-width:\s*640px/.test(m))))
    .filter(({ r }) => {
      try {
        return el.matches(r.selector);
      } catch {
        return false;
      }
    })
    .map((h) => ({ ...h, spec: specificity(h.r.selector) }))
    .sort((a, b) => a.spec - b.spec || a.order - b.order);
  const out: Record<string, string> = {};
  const important = new Set<string>();
  for (const { r } of hits) {
    for (const d of r.body.split(';')) {
      const i = d.indexOf(':');
      if (i < 0) continue;
      const raw = d.slice(i + 1).replace(/\s+/g, ' ').trim();
      const imp = raw.endsWith('!important');
      for (const [p, v] of expand(d.slice(0, i).trim(), raw.replace(/\s*!important$/, ''))) {
        if (important.has(p) && !imp) continue;
        out[p] = v;
        if (imp) important.add(p);
      }
    }
  }
  return out;
}

const month = (open: string) => `<th class="num" ${open}><span class="plan-month">2099-02</span></th>`;
const PILL = '<span class="plan-change"><span class="plan-change-arrow">▲</span><span class="plan-change-num">10</span></span>';
const row = (cls: string, first: string) =>
  `<tr class="${cls}">${first}<td class="num is-same">1</td><td class="num is-changed">${PILL}<button class="plan-amount">2</button></td><td class="num">3</td></tr>`;

document.body.innerHTML = `<section class="panel panel-cream panel-plan card-rows" aria-labelledby="plan-ahead">
<div class="data-table-wrap"><table class="data-table">
<thead><tr><th>Category</th>${month('')}${month('data-open-month=""')}<th class="num"><span class="plan-month">2099-04</span></th></tr></thead>
<tbody>
${row('', '<td class="cat-stripe">Food</td>')}
${row('plan-sub', '<td>Groceries</td>')}
${row('editing', '<td>Markets<div class="plan-editor"></div></td>')}
${row('plan-total', '<td>Total planned</td>')}
</tbody></table></div></section>`;

const $ = (sel: string) => document.querySelector(sel) as Element;
const all = (sel: string) => [...document.querySelectorAll(sel)];
const none = (v: string | undefined) => v === undefined || /^(0(px)?|none|transparent)(\s|$)/.test(v);
const table = $('table');
const bodyCells = all('tbody tr:not(.editing) td');
const name = (el: Element) => (el.parentElement?.className || 'category') + ' ' + el.className + ' ' + el.textContent;

describe('MF-51 calm Plan table', () => {
  it('months are 12px apart, rows touch', () => {
    expect(style(table)['border-spacing']).toBe('12px 0');
  });

  it('on a phone months are 7px apart', () => {
    expect(style(table, true)['border-spacing']).toBe('7px 0');
  });

  it('body cells have no background, side borders, radius or top line; the editing row keeps its colour', () => {
    const bad: string[] = [];
    for (const td of bodyCells) {
      const s = style(td);
      const first = td === td.parentElement!.firstElementChild;
      if (!first && !none(s['background'])) bad.push(name(td) + ': background ' + s['background']);
      if (!none(s['border-radius'])) bad.push(name(td) + ': radius ' + s['border-radius']);
      if (!none(s['border-top'])) bad.push(name(td) + ': border-top ' + s['border-top']);
      // the stripe on the left and the edge of the pinned column are not card borders
      if (!first && !none(s['border-left'])) bad.push(name(td) + ': border-left ' + s['border-left']);
      if (!first && !none(s['border-right'])) bad.push(name(td) + ': border-right ' + s['border-right']);
    }
    expect(bad).toEqual([]);
    for (const td of all('tr.editing td.num')) expect(style(td)['background']).toBe('var(--row-editing)');
    expect(style($('tr.editing td'))['background']).toContain('var(--row-editing)');
    expect(style($('td.cat-stripe'))['border-left']).toMatch(/var\(--cat\)/);
  });

  it('each body cell has a 1px line under it, the total row has none', () => {
    for (const td of all('tbody tr:not(.editing):not(.plan-total) td')) expect(style(td)['border-bottom'], name(td)).toBe('1px solid var(--line)');
    for (const td of all('tr.plan-total td')) expect(none(style(td)['border-bottom']), name(td)).toBe(true);
  });

  it('the pinned first column has a solid --plan-under background', () => {
    for (const td of all('tbody tr:not(.editing) td:first-child')) expect(style(td)['background'], name(td)).toBe('var(--plan-under)');
  });

  it('a month header is a right-aligned card', () => {
    const el = $('.plan-month');
    const s = style(el);
    const got = {
      display: s['display'],
      background: s['background'],
      borders: SIDES.map((side) => s['border-' + side]),
      radius: s['border-radius'],
      padding: SIDES.map((side) => s['padding-' + side]),
      align: s['text-align'] ?? style(el.parentElement!)['text-align'],
      weight: s['font-weight'],
    };
    expect(got).toEqual({
      display: 'block',
      background: 'var(--row)',
      borders: Array(4).fill('1px solid var(--line)'),
      radius: 'var(--r-row)',
      padding: ['8px', '12px', '8px', '12px'],
      align: 'right',
      weight: '600',
    });
  });

  it('the open month card has a 2px --fill-strong outline inside it, the others none', () => {
    const open = style($('th[data-open-month] .plan-month'));
    expect([open['outline'], open['outline-offset']]).toEqual(['2px solid var(--fill-strong)', '-2px']);
    expect(none(style($('.plan-month'))['outline'])).toBe(true);
  });

  it('an unchanged amount is --ink-3', () => {
    for (const td of all('tbody tr:not(.plan-total) td.is-same')) expect(style(td)['color'], name(td)).toBe('var(--ink-3)');
  });

  it('a changed amount is --ink and 600', () => {
    for (const td of all('tbody tr:not(.plan-total) td.is-changed')) {
      expect([style(td)['color'], style(td)['font-weight']], name(td)).toEqual(['var(--ink)', '600']);
    }
  });

  it('the pill is small accent text, weight 500, 6px before the amount', () => {
    const s = style($('.plan-change'));
    expect([s['background'], s['color'], s['border-radius'], s['font-weight'], s['margin-right']]).toEqual([
      'var(--accent-tint)',
      'var(--accent-ink)',
      'var(--r-pill)',
      '500',
      '6px',
    ]);
    expect(s['font-size']).toMatch(/var\(--fs-(small|eyebrow)\)/);
  });

  it('on a phone only the arrow of the pill shows', () => {
    expect(style($('.plan-change-num'), true)['display']).toBe('none');
    expect(style($('.plan-change-num'))['display']).not.toBe('none');
    expect(style($('.plan-change-arrow'), true)['display']).not.toBe('none');
  });

  it('on a phone month columns are 110px and the category column 100px', () => {
    for (const el of all('thead th.num, tbody tr:not(.editing) td.num')) {
      const s = style(el, true);
      expect(s['width'] ?? s['min-width'], name(el)).toBe('110px');
    }
    for (const el of all('thead th:first-child, tbody td:first-child')) expect(style(el, true)['width'], name(el)).toBe('100px');
  });
});

describe('MF-51 expected income and what is left', () => {
  const host = document.createElement('div');
  const card = (cls: string, left: string) =>
    `<th class="num"><span class="plan-month${cls}">2099-02<span class="plan-left">${left}</span><span class="plan-left-note">left after plan</span></span></th>`;
  beforeAll(() => {
    host.innerHTML = `<section class="panel panel-cream panel-plan card-rows" aria-labelledby="plan-ahead">
<div class="data-table-wrap"><table class="data-table">
<thead><tr><th>Category</th>${card('', '+10')}${card(' is-short', '−10')}</tr></thead>
<tbody><tr class="plan-section"><td>Expected income</td><td></td><td></td></tr></tbody></table></div></section>`;
    document.body.append(host);
  });
  afterAll(() => host.remove());
  const q = (sel: string) => host.querySelector(sel) as Element;

  it('a short month is on --over-bg with the left amount in --over, the others are not', () => {
    expect(style(q('.plan-month.is-short'))['background']).toBe('var(--over-bg)');
    expect(style(q('.plan-month.is-short .plan-left'))['color']).toBe('var(--over)');
    expect(style(q('.plan-month:not(.is-short)'))['background']).toBe('var(--row)');
    expect(style(q('.plan-month:not(.is-short) .plan-left'))['color']).not.toBe('var(--over)');
  });

  it('a left amount above zero is --ok, zero is --ink', () => {
    const left = q('.plan-month:not(.is-short) .plan-left');
    expect(style(left)['color'] ?? 'var(--ink)').toBe('var(--ink)');
    left.classList.add('is-plus');
    expect(style(left)['color']).toBe('var(--ok)');
    left.classList.remove('is-plus');
  });

  it('the left amount is in the h2 size, weight 600, on its own line', () => {
    const s = style(q('.plan-left'));
    expect([s['font-size'], s['font-weight'], s['display']]).toEqual(['calc(var(--fs-h2) * var(--fs-scale))', '600', 'block']);
  });

  it('a section label is small uppercase --ink-3 text in the pinned column', () => {
    const td = q('tr.plan-section td');
    for (const phone of [false, true]) {
      const s = style(td, phone);
      expect(s['color']).toBe('var(--ink-3)');
      expect(s['text-transform']).toBe('uppercase');
      expect(s['font-size']).toMatch(/var\(--fs-(small|eyebrow)\)/);
      expect([s['position'], s['left'], s['background']]).toEqual(['sticky', '0', 'var(--plan-under)']);
    }
  });
});
