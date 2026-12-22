import { beforeAll, describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { catVars, derive, PRESETS } from '../palette';

// The real stylesheet goes into the page, so jsdom resolves which rule wins (it doesn't do layout or variables).
const css: string = readFileSync('src/styles/app.css', 'utf8');

function styleOf(html: string, target: string): CSSStyleDeclaration {
  document.body.innerHTML = html;
  return getComputedStyle(document.querySelector(target)!);
}

beforeAll(() => {
  const s = document.createElement('style');
  s.textContent = css;
  document.head.append(s);
});

describe('display fixes: the app matches the boards', () => {
  it('Plan: the table grows with its amounts at every width and never gets narrower than the panel', () => {
    const t = styleOf('<section aria-labelledby="plan-ahead" class="card-rows"><table class="data-table"></table></section>', 'table');
    expect(t.tableLayout).toBe('auto');
    expect(t.width).toBe('max-content');
    expect(t.minWidth).toBe('100%');
    expect(css).not.toMatch(/plan-ahead[^{}]*\.data-table \{[^}]*table-layout: fixed/);
  });

  it('the theme button has no padding inside its segmented wrapper, so the icon is centred', () => {
    const b = styleOf('<span class="segmented theme-seg"><button class="theme-toggle"></button></span>', 'button');
    expect(b.paddingTop).toBe('0px');
    expect(b.paddingLeft).toBe('0px');
  });

  it('Plan, add a line: the selects are as high as the inputs and buttons', () => {
    const h = (html: string, sel: string) => styleOf(html, sel).height;
    const select = h('<div class="select"><button class="select-trigger al-select"></button></div>', 'button');
    expect(select).toBe(h('<input class="field">', 'input'));
    expect(select).toBe(h('<button class="btn"></button>', 'button'));
  });

  // jsdom has no layout, so the contract is what makes a row's height independent of its content:
  // the cells have a fixed line height in px and nothing inside them can stretch that line.
  // jsdom drops a margin shorthand that holds var(), so the margins must be readable as written.
  it.each(['tx-review', 'tx-group-0'])('Transactions %s: a row with the edit button or the Edited chip is as high as a plain row', (id) => {
    const html = `<section aria-labelledby="${id}" class="card-rows"><table class="data-table"><tbody><tr><td><span class="chip tx-edited">Edited</span><button class="btn btn-ghost btn-icon tx-edit-btn"></button></td></tr></tbody></table></section>`;
    const line = styleOf(html, 'td').lineHeight;
    expect(line, 'line height of a cell').toMatch(/^[\d.]+px$/);
    const b = styleOf(html, 'button');
    const px = (v: string) => parseFloat(v || '0');
    expect(px(b.height) + px(b.marginTop) + px(b.marginBottom), 'height the button takes in the line').toBeLessThanOrEqual(px(line));
    // "middle" is measured from the text baseline and adds a pixel to the line
    expect(b.verticalAlign).toMatch(/^(top|bottom)$/);
  });

  it('This cycle, dark theme: the over-plan part of a bar has the same colour as in light', () => {
    for (const hex of PRESETS) {
      const vars = catVars(hex) as Record<string, string>;
      expect(vars['--cat-over-d'], hex).toBe(derive(hex).lOver);
      expect(vars['--cat-over-l'], hex).toBe(derive(hex).lOver);
      expect(vars['--cat-ink-d'], hex).toBe(derive(hex).dStrong);
    }
  });

  it('a dropdown list opens in front of a dialog', () => {
    const z = (cls: string) => Number(styleOf(`<div class="${cls}"></div>`, 'div').zIndex);
    expect(z('select-list')).toBeGreaterThan(z('modal-backdrop'));
  });

  it('Transactions: the detail row left empty by the dialog takes no space', () => {
    const td = styleOf('<table class="data-table"><tbody><tr class="row-detail"><td></td></tr></tbody></table>', 'td');
    expect(td.paddingTop).toBe('0px');
    expect(td.paddingLeft).toBe('0px');
  });

  // jsdom doesn't apply media queries, so the phone rules are read from the stylesheet text.
  it('Change category on a phone: the dialog is not pinned to the table and its fields keep their height', () => {
    expect(css).toMatch(/\.modal\.tx-editor \{ position: static; width: min\(440px, 100%\); \}/);
    expect(css).toMatch(/\.modal\.tx-editor \.field-box \{ flex: none; \}/);
  });

  it('This cycle: the donut card is only as high as its content', () => {
    const html = '<div class="cycle" data-layout="desktop"><div class="cycle-cols"><section class="panel p-sky"></section><section class="panel p-salmon"></section></div></div>';
    const own = styleOf(html, '.p-salmon').alignSelf;
    const parent = styleOf(html, '.cycle-cols').alignItems;
    expect(own === 'auto' || own === '' ? parent : own).toMatch(/^(start|flex-start)$/);
  });

  it('This cycle: the donut total and its label use the board sizes, body and eyebrow', () => {
    const last = (sel: string) => [...css.matchAll(new RegExp('^' + sel.replace(/[.]/g, '\\.') + ' \\{([^}]*)\\}', 'gm'))].map((m) => m[1].match(/font-size: ([^;]+);/)?.[1]).filter(Boolean).pop();
    expect(last('.donut-hole b')).toContain('--fs-body');
    expect(last('.donut-hole .small')).toContain('--fs-eyebrow');
  });

  it('This cycle: the donut ring is as thin as on the board, 20 of a 65 radius', () => {
    const stroke = Number(css.match(/\.donut-slice \{[^}]*stroke-width: ([\d.]+)/)![1]);
    const tsx: string = readFileSync('src/screens/cyclePanels.tsx', 'utf8');
    const outer = Number(tsx.match(/const R = ([\d.]+);/)![1]) + stroke / 2;
    expect(outer).toBe(73);
    expect(stroke / outer).toBeCloseTo(20 / 65, 2);
  });
});
