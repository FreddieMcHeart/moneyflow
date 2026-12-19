// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

// MF-32/T2 (red): spec section 6 rules 2, 4, 5. jsdom does not apply CSS, so app.css is read as text. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8').replace(/\s+/g, ' ');

function rule(selector: string): string {
  const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = appCss.match(new RegExp('(?:^|\\})\\s*' + esc + ' \\{([^}]*)\\}'));
  return m ? (m[1] as string) : '(no such rule)';
}

describe('MF-32/T2 theme rule pair', () => {
  it('* picks the light shades', () => {
    const body = rule('*');
    for (const [p, s] of [['--cat', 'l'], ['--cat-over', 'over-l'], ['--cat-tint', 'tint-l'], ['--cat-ink', 'ink-l']] as const) {
      expect(body, p).toContain(p + ': var(--cat-' + s + ');');
    }
  });

  it(':root[data-theme="dark"] * picks the dark shades', () => {
    const body = rule(':root[data-theme="dark"] *');
    for (const [p, s] of [['--cat', 'd'], ['--cat-over', 'over-d'], ['--cat-tint', 'tint-d'], ['--cat-ink', 'ink-d']] as const) {
      expect(body, p).toContain(p + ': var(--cat-' + s + ');');
    }
  });
});

describe('MF-32/T2 over-plan bar', () => {
  it('.bar i.o is the base-then-over gradient split at --keep, with today\'s tokens as fallbacks', () => {
    expect(rule('.bar i.o')).toMatch(
      /background: linear-gradient\(to right, var\(--cat, var\(--fill-strong\)\) var\(--keep\), var\(--cat-over, var\(--over\)\) var\(--keep\)\)/,
    );
  });
});

describe('MF-32/T2 chips', () => {
  const cases: [string, string, string][] = [
    ['.chip-cat', 'var(--chip-bg)', 'var(--ink-2)'],
    ['.chip-cat-over', 'var(--over-bg)', 'var(--over)'],
    ['.chip-cat-paid', 'var(--ok-bg)', 'var(--ok)'],
  ];
  it.each(cases)('%s takes the category tint and ink, falling back to its old tokens', (sel, bg, ink) => {
    const body = rule(sel);
    expect(body).toContain('background: var(--cat-tint, ' + bg + ')');
    expect(body).toContain('color: var(--cat-ink, ' + ink + ')');
  });

  it('.chip-none sets the neutral background and ink explicitly', () => {
    const body = rule('.chip-none');
    expect(body).toContain('background: var(--chip-bg)');
    expect(body).toContain('color: var(--ink-2)');
  });
});
