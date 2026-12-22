// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

// MF-32/T3 (red): spec section 6 rule 6. jsdom does not apply CSS, so app.css is read as text. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8').replace(/\s+/g, ' ');

function rule(selector: string): string {
  const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = appCss.match(new RegExp('(?:^|\\})\\s*' + esc + ' \\{([^}]*)\\}'));
  return m ? (m[1] as string) : '(no such rule)';
}

describe('MF-32/T3 donut and swatch rules', () => {
  it('.donut-slice strokes with the category colour, 22.5 wide', () => {
    const body = rule('.donut-slice');
    expect(body).toContain('stroke: var(--cat, var(--cat-none));');
    expect(body).toMatch(/stroke-width: 22\.5;/);
  });

  it('.donut-track is 22.5 wide and keeps --track-bg', () => {
    const body = rule('.donut-track');
    expect(body).toMatch(/stroke-width: 22\.5;/);
    expect(body).toContain('stroke: var(--track-bg);');
  });

  it('.swatch takes its background from the category colour', () => {
    expect(rule('.swatch')).toContain('background: var(--cat, var(--cat-none));');
  });

  it('MF-38/T5: .donut-total does not wrap', () => {
    expect(rule('.donut-total')).toContain('white-space: nowrap;');
  });

  it('no donut rule keeps stroke-width 28', () => {
    expect(rule('.donut-slice')).not.toMatch(/stroke-width: 28/);
    expect(rule('.donut-track')).not.toMatch(/stroke-width: 28/);
  });
});
