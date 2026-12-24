import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// jsdom does not apply stylesheets, so the rule text is asserted (MF-19/T3, spec section 7a). Tests run with cwd web/.
const css: string = readFileSync('src/styles/app.css', 'utf8');

type Rule = { selectors: string[]; body: string };
const rules: Rule[] = css
  .split('}')
  .map((chunk) => {
    const i = chunk.lastIndexOf('{');
    if (i < 0) return null;
    const head = chunk.slice(0, i).replace(/\/\*[\s\S]*?\*\//g, '');
    return { selectors: head.split(',').map((s) => s.trim()).filter(Boolean), body: chunk.slice(i + 1) };
  })
  .filter((r): r is Rule => r !== null);

// All declaration bodies of rules whose selector list contains the exact selector.
function bodyOf(selector: string): string {
  return rules.filter((r) => r.selectors.includes(selector)).map((r) => r.body).join(';');
}
function has(body: string, prop: string, value: string): boolean {
  const re = new RegExp('(^|[;\\s])' + prop.replace(/[-]/g, '\\-') + ':\\s*' + value.replace(/[.()*+?^$|\\[\]]/g, '\\$&') + '\\s*(!important)?\\s*(;|$)');
  return re.test(body);
}
function expectDecls(selector: string, decls: [string, string][]) {
  const body = bodyOf(selector);
  expect(body, selector + ' has no rule').not.toBe('');
  for (const [p, v] of decls) expect(has(body, p, v), selector + ' lacks ' + p + ': ' + v + ' in {' + body.trim() + '}').toBe(true);
}
// Index of the first rule whose selector list contains every given selector (-1 when none).
function ruleIndex(...sels: string[]): number {
  return rules.findIndex((r) => sels.every((s) => r.selectors.includes(s)));
}
function expectAfter(later: number, earlier: number, what: string) {
  expect(earlier, what + ': earlier rule missing').toBeGreaterThanOrEqual(0);
  expect(later, what + ': later rule missing').toBeGreaterThanOrEqual(0);
  expect(later, what).toBeGreaterThan(earlier);
}

describe('MF-19/T3 Juice port, editor styles (spec 7a)', () => {
  it('.data-table tbody tr:has(.plan-editor) uses the editing row token', () => {
    expectDecls('.data-table tbody tr:has(.plan-editor)', [['background', 'var(--row-editing)']]);
  });
  it('.data-table tbody tr:has(.plan-editor) td has light borders and 8px vertical padding', () => {
    expectDecls('.data-table tbody tr:has(.plan-editor) td', [
      ['border-top-color', 'var(--row-editing-border)'], ['border-bottom-color', 'var(--row-editing-border)'], ['padding-top', '8px'], ['padding-bottom', '8px'],
    ]);
  });
  it('.data-table tbody tr:has(.plan-editor) td:first-child', () => {
    expectDecls('.data-table tbody tr:has(.plan-editor) td:first-child', [
      ['border-left-color', 'var(--row-editing-border)'], ['font-weight', '500'], ['color', 'var(--ink)'],
    ]);
  });
  it('.data-table tbody tr:has(.plan-editor) td:last-child', () => {
    expectDecls('.data-table tbody tr:has(.plan-editor) td:last-child', [['border-right-color', 'var(--row-editing-border)']]);
  });
  it('.data-table td:has(> .plan-editor) is left aligned, wrapping, padded (important)', () => {
    expectDecls('.data-table td:has(> .plan-editor)', [
      ['text-align', 'left !important'], ['white-space', 'normal !important'], ['padding', '6px 8px !important'],
    ]);
  });
  it('.plan-editor is a column flex with a 6px gap and the UI font', () => {
    expectDecls('.plan-editor', [['display', 'flex'], ['flex-direction', 'column'], ['gap', '6px'], ['font-family', 'var(--f-ui)']]);
  });
  it('.plan-editor-row is a centred nowrap flex row with a 5px gap', () => {
    expectDecls('.plan-editor-row', [['display', 'flex'], ['align-items', 'center'], ['gap', '5px'], ['flex-wrap', 'nowrap']]);
  });
  it('.plan-editor-amount only lays out the field and the currency (T8: the input is the .field, the box is gone)', () => {
    expectDecls('.plan-editor-amount', [['display', 'inline-flex'], ['align-items', 'center'], ['gap', 'var(--s2)']]);
  });
  it('.plan-editor-amount.has-error turns the field border red', () => {
    expectDecls('.plan-editor-amount.has-error .field', [['border-color', 'var(--field-error-border)']]);
  });
  it('.plan-editor-amount input is the .field with a right-aligned tabular amount (T8)', () => {
    expectDecls('.plan-editor-amount input', [
      ['width', '96px'], ['font-family', 'inherit'], ['font-weight', '500'], ['font-variant-numeric', 'tabular-nums'], ['text-align', 'right'],
    ]);
  });
  it('.plan-editor-cur is the small muted currency label', () => {
    expectDecls('.plan-editor-cur', [
      ['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['line-height', '14px'], ['color', 'var(--ctl-ink-muted)'], ['font-weight', '500'], ['user-select', 'none'],
    ]);
  });
  it('.plan-editor-note is the small muted hint', () => {
    expectDecls('.plan-editor-note', [['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['line-height', '14px'], ['color', 'var(--note-ink)']]);
  });
  it('.plan-editor-error is red and comes after .plan-editor-note', () => {
    expectDecls('.plan-editor-error', [['color', 'var(--error-ink)'], ['font-weight', '500']]);
    expectAfter(ruleIndex('.plan-editor-error'), ruleIndex('.plan-editor-note'), '.plan-editor-error after .plan-editor-note');
  });

  it('review fix: the open sub row label is weight 500 over the plan-sub rule', () => {
    expectDecls('.card-rows .data-table tr.plan-sub:has(.plan-editor) td:first-child', [['font-weight', '500']]);
  });

  it('MF-19/T4: the old only-child and input + button selectors are gone from app.css', () => {
    expect(css).not.toContain('.cat-token > button:only-child');
    expect(css).not.toContain('.cat-token > input + button');
  });
});
