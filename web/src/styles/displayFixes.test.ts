import { beforeAll, describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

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

  it('Transactions: the edit button does not make its row higher than a row without one', () => {
    const b = styleOf('<table class="data-table"><tbody><tr><td><button class="btn btn-ghost btn-icon tx-edit-btn"></button></td></tr></tbody></table>', 'button');
    // 22px button, 16px line
    expect(parseFloat(b.height) + parseFloat(b.marginTop) + parseFloat(b.marginBottom)).toBeLessThanOrEqual(16);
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
