import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-42 (red): the toast follows the Kit board. Tests run with cwd web/.
const css: string = (readFileSync('src/styles/app.css', 'utf8') as string).replace(/\/\*[\s\S]*?\*\//g, ' ');
// innermost rules only, so rules inside @media are read too
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].flatMap((m) => {
  const decls = (m[2] ?? '').split(';').filter((d) => d.includes(':')).map((d) => {
    const i = d.indexOf(':');
    return [d.slice(0, i).trim(), d.slice(i + 1).replace(/\s+/g, ' ').trim()] as const;
  });
  return (m[1] ?? '').split(',').map((s) => ({ selector: s.replace(/\s+/g, ' ').trim(), decls }));
});
// the merged declarations of every rule whose selector matches, later ones win
const styleOf = (selector: RegExp): Record<string, string> =>
  Object.fromEntries(rules.filter((r) => selector.test(r.selector)).flatMap((r) => r.decls));

const toast = /^\.toast$/;
const button = /^\.toast (\.btn(-ghost)?|button)$/;
const dot = /^(\.toast )?\.toast-dot$/;
const small = 'calc(var(--fs-small) * var(--fs-scale))';

describe('toast, Kit board', () => {
  it('is a popover card with a soft border and keeps its shadow', () => {
    expect(styleOf(toast)).toMatchObject({
      background: 'var(--popover-bg)',
      border: '1px solid var(--border-card-soft)',
      'border-radius': 'var(--r-card)',
      color: 'var(--ink)',
      'box-shadow': '0 10px 28px var(--shadow-popover)',
    });
  });

  it('writes the message in the small size', () => {
    expect(styleOf(toast)['font-size']).toBe(small);
  });

  it('writes the action in the small size', () => {
    // the .btn class sets its own size, so the toast has to say it for the button
    expect(['inherit', small]).toContain(styleOf(button)['font-size']);
  });

  it('colours the action with the accent ink', () => {
    expect(styleOf(button).color).toBe('var(--accent-ink)');
  });

  it('lets hover and disabled win over the accent ink', () => {
    // .toast .btn-ghost comes after .btn-ghost:hover and .btn:disabled with equal weight, so it has to repeat them
    expect(styleOf(/^\.toast \.btn-ghost:hover$/).color).toBe('var(--ink)');
    expect(styleOf(/^\.toast \.btn-ghost:disabled$/).color).toBe('var(--btn-disabled-ink)');
  });

  it('draws an 8px round dot that does not shrink', () => {
    const d = styleOf(dot);
    expect(d).toMatchObject({ width: '8px', height: '8px', 'border-radius': '50%', background: 'var(--kept-dot)' });
    expect(d.flex === 'none' || d['flex-shrink'] === '0' || /^0 0\b/.test(d.flex ?? '')).toBe(true);
  });

  it('uses no strong fill tokens in any .toast rule', () => {
    const bad = rules
      .filter((r) => /\.toast(?![\w])/.test(r.selector))
      .flatMap((r) => r.decls.filter(([, v]) => /--(on-)?fill-strong/.test(v)).map(([p, v]) => r.selector + ' ' + p + ': ' + v));
    expect(bad).toEqual([]);
  });
});
