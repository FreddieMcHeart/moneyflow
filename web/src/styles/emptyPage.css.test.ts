// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

// MF-50/T5 B0: the empty state of a whole page. Tests run with cwd web/.
const css: string = (readFileSync('src/styles/app.css', 'utf8') as string).replace(/\/\*[\s\S]*?\*\//g, ' ');
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
  selectors: (m[1] ?? '').split(',').map((s) => s.replace(/\s+/g, ' ').trim()),
  decls: (m[2] ?? '').split(';').filter((d) => d.includes(':')).map((d) => {
    const i = d.indexOf(':');
    return [d.slice(0, i).trim(), d.slice(i + 1).replace(/\s+/g, ' ').trim()] as const;
  }),
}));
const styleOf = (selector: string): Record<string, string> =>
  Object.fromEntries(rules.filter((r) => r.selectors.includes(selector)).flatMap((r) => r.decls));

describe('app.css: the empty page', () => {
  it('has a 56px icon circle', () => {
    expect(styleOf('.empty-page .empty-icon')).toMatchObject({ width: '56px', height: '56px' });
  });

  it('has a 24px icon and no panel heading gap under the title', () => {
    expect(styleOf('.empty-page .empty-icon svg')).toMatchObject({ width: '24px', height: '24px' });
    expect(styleOf('.empty-page .empty-title')).toMatchObject({ margin: '0', 'font-weight': '600' });
  });

  it('widens only its own buttons, not the ones in the add form', () => {
    expect(styleOf('.empty-page .btn')).toEqual({});
    for (const own of ['.empty-page > .btn', '.empty-page .al-buttons .btn']) expect(styleOf(own)).toMatchObject({ 'min-width': '130px' });
  });

  it('takes colours, radii, gaps and font sizes from tokens only', () => {
    const own = rules.filter((r) => r.selectors.some((s) => s.includes('.empty-page')));
    expect(own.length).toBeGreaterThan(0);
    for (const { selectors, decls } of own) {
      for (const [prop, value] of decls) {
        const at = selectors.join(', ') + ' ' + prop + ': ' + value;
        expect(value, at).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|oklch)\(/i);
        if (/radius|gap$|^padding|^margin|^font-size/.test(prop)) expect(value, at).not.toMatch(/\d(?:px|rem|em)\b/);
      }
    }
  });

  it('leaves the small empty state in panels at 40px', () => {
    expect(styleOf('.empty-icon')).toMatchObject({ width: '40px', height: '40px' });
  });
});
