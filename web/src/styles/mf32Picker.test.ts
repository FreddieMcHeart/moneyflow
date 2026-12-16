import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-32/T1 review: the colour popover is a 10-column grid of 22px swatches.
// jsdom does not lay out, so the CSS text is read from disk. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8').replace(/\s+/g, ' ');

function rule(selector: string, css: string = appCss): string {
  const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = css.match(new RegExp('(?:^|[}\\s])' + esc + ' \\{([^}]*)\\}'));
  return m ? m[1] : '';
}

describe('MF-32/T1 colour popover layout', () => {
  it('the free-colour row spans every grid column, so it never sits in one 22px cell', () => {
    expect(rule('.color-popover .cat-edit')).toMatch(/grid-column: 1 \/ -1/);
  });

  it('on a phone the popover drops to 5 columns, so 20 swatches fit inside 80vw at 360px', () => {
    const media = appCss.match(/@media \(max-width: (\d+)px\) \{[^@]*?\.color-popover \{([^}]*)\}/);
    expect(media, 'a max-width media query that sets .color-popover columns').not.toBeNull();
    const [, bp, body] = media as RegExpMatchArray;
    expect(Number(bp)).toBeGreaterThanOrEqual(400);
    expect(body).toMatch(/grid-template-columns: repeat\(5, 22px\)/);
    // 5 x 22 + 4 x 8 gap + 2 x 10 padding + 2 border = 164px, under 80vw at 360px (288px)
    expect(5 * 22 + 4 * 8 + 2 * 10 + 2).toBeLessThanOrEqual(0.8 * 360);
  });
});
