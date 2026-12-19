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
  it('.plan-editor-amount is the amount group box', () => {
    expectDecls('.plan-editor-amount', [
      ['display', 'inline-flex'], ['align-items', 'center'], ['background', 'var(--field-bg)'], ['border', '1px solid var(--field-border)'],
      ['border-radius', 'var(--r-sm)'], ['height', '26px'], ['padding', '0 7px 0 8px'], ['gap', '5px'], ['transition', 'border-color 150ms ease'],
    ]);
  });
  it('.plan-editor-amount:focus-within turns the border to ink', () => {
    expectDecls('.plan-editor-amount:focus-within', [['border-color', 'var(--ink)']]);
  });
  it('.plan-editor-amount.has-error turns the border red', () => {
    expectDecls('.plan-editor-amount.has-error', [['border-color', 'var(--field-error-border)']]);
  });
  it('.plan-editor-amount input is the borderless amount input', () => {
    expectDecls('.plan-editor-amount input', [
      ['width', '72px'], ['border', '0'], ['background', 'transparent'], ['color', 'var(--field-ink)'], ['font-family', 'inherit'],
      ['font-size', 'calc(var(--fs-body) * var(--fs-scale))'], ['line-height', '16px'], ['font-weight', '500'], ['font-variant-numeric', 'tabular-nums'],
      ['text-align', 'right'], ['outline', 'none'],
    ]);
  });
  it('.plan-editor-cur is the small muted currency label', () => {
    expectDecls('.plan-editor-cur', [
      ['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['line-height', '14px'], ['color', 'var(--ctl-ink-muted)'], ['font-weight', '500'], ['user-select', 'none'],
    ]);
  });
  it('.plan-editor .btn is the Cancel button look', () => {
    expectDecls('.plan-editor .btn', [
      ['height', '26px'], ['padding', '0 8px'], ['border-radius', 'var(--r-sm)'], ['border', '1px solid var(--border-control)'], ['background', 'var(--btn-bg)'],
      ['color', 'var(--ctl-ink-muted)'], ['font-family', 'inherit'], ['font-size', 'calc(var(--fs-body) * var(--fs-scale))'], ['font-weight', '400'], ['cursor', 'pointer'],
      ['transition', 'background 150ms ease, color 150ms ease'], ['white-space', 'nowrap'],
    ]);
  });
  it('.plan-editor .btn:hover', () => {
    expectDecls('.plan-editor .btn:hover', [['background', 'var(--btn-subtle-hover-bg)'], ['color', 'var(--ink)']]);
  });
  it('.plan-editor .btn-primary is the Save look and comes after the .plan-editor .btn rule', () => {
    expectDecls('.plan-editor .btn-primary', [
      ['padding', '0 9px'], ['border', '1px solid var(--btn-save-border)'], ['background', 'var(--btn-save-bg)'], ['color', 'var(--on-fill-strong)'],
      ['font-weight', '500'], ['transition', 'background 150ms ease, transform 100ms ease, opacity 150ms ease'],
    ]);
    expectAfter(ruleIndex('.plan-editor .btn-primary'), ruleIndex('.plan-editor .btn'), '.plan-editor .btn-primary after .plan-editor .btn');
  });
  it('.plan-editor .btn-primary:hover:not(:disabled)', () => {
    expectDecls('.plan-editor .btn-primary:hover:not(:disabled)', [['background', 'var(--btn-save-hover-bg)']]);
  });
  it('.plan-editor .btn-primary:active:not(:disabled)', () => {
    expectDecls('.plan-editor .btn-primary:active:not(:disabled)', [['transform', 'translateY(1px)']]);
  });
  it('.plan-editor .btn-primary:disabled', () => {
    expectDecls('.plan-editor .btn-primary:disabled', [
      ['background', 'var(--btn-save-disabled-bg)'], ['border-color', 'var(--border-control)'], ['color', 'var(--btn-disabled-ink)'], ['cursor', 'not-allowed'],
    ]);
  });
  it('.plan-editor-token is a grid and comes after the .plan-editor-row rule', () => {
    expectDecls('.plan-editor-token', [
      ['display', 'grid'], ['grid-template-columns', 'auto auto'], ['justify-content', 'start'], ['align-items', 'center'],
      ['column-gap', '5px'], ['row-gap', '3px'],
    ]);
    expectAfter(ruleIndex('.plan-editor-token'), ruleIndex('.plan-editor-row'), '.plan-editor-token after .plan-editor-row');
  });
  it('.plan-editor-token .plan-editor-note spans the whole grid row', () => {
    expectDecls('.plan-editor-token .plan-editor-note', [['grid-column', '1 / -1']]);
  });
  it('.plan-editor-token input and .cat-token input share one rule with the token input look', () => {
    expect(ruleIndex('.plan-editor-token input', '.cat-token input'), 'no rule lists both selectors').toBeGreaterThanOrEqual(0);
    expectDecls('.plan-editor-token input', [
      ['height', '24px'], ['width', '132px'], ['padding', '0 8px'], ['border-radius', 'var(--r-sm)'], ['border', '1px solid var(--field-border)'],
      ['background', 'var(--field-bg)'], ['color', 'var(--field-ink)'], ['font-family', 'inherit'], ['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['outline', 'none'],
      ['transition', 'border-color 150ms ease'],
    ]);
  });
  it('the token input placeholder uses the placeholder token (shared selector list)', () => {
    expect(ruleIndex('.plan-editor-token input::placeholder', '.cat-token input::placeholder'), 'no shared placeholder rule').toBeGreaterThanOrEqual(0);
    expectDecls('.plan-editor-token input::placeholder', [['color', 'var(--placeholder-ink)']]);
  });
  it('the token input focus border is ink (shared selector list)', () => {
    expect(ruleIndex('.plan-editor-token input:focus', '.cat-token input:focus'), 'no shared focus rule').toBeGreaterThanOrEqual(0);
    expectDecls('.plan-editor-token input:focus', [['border-color', 'var(--ink)']]);
  });
  it('.plan-editor-token .btn and .cat-token button share one rule, after .plan-editor .btn-primary', () => {
    const idx = ruleIndex('.plan-editor-token .btn', '.cat-token button');
    expect(idx, 'no rule lists both selectors').toBeGreaterThanOrEqual(0);
    expectAfter(idx, ruleIndex('.plan-editor .btn-primary'), 'token button rule after .plan-editor .btn-primary');
    expectDecls('.plan-editor-token .btn', [
      ['height', '24px'], ['padding', '0 9px'], ['border-radius', 'var(--r-sm)'], ['border', '0'], ['background', 'var(--btn-token-bg)'], ['color', 'var(--btn-token-ink)'],
      ['font-family', 'inherit'], ['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['font-weight', '500'], ['cursor', 'pointer'], ['white-space', 'nowrap'],
      ['transition', 'background 150ms ease'],
    ]);
  });
  it('the token button hover uses the btn-hover token (shared selector list)', () => {
    expect(ruleIndex('.plan-editor-token .btn:hover', '.cat-token button:hover'), 'no shared hover rule').toBeGreaterThanOrEqual(0);
    expectDecls('.plan-editor-token .btn:hover', [['background', 'var(--btn-hover)']]);
  });
  it('.plan-editor-note is the small muted hint', () => {
    expectDecls('.plan-editor-note', [['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['line-height', '14px'], ['color', 'var(--note-ink)']]);
  });
  it('.plan-editor-error is red and comes after .plan-editor-note', () => {
    expectDecls('.plan-editor-error', [['color', 'var(--error-ink)'], ['font-weight', '500']]);
    expectAfter(ruleIndex('.plan-editor-error'), ruleIndex('.plan-editor-note'), '.plan-editor-error after .plan-editor-note');
  });
  it('.cat-token is the card-surface bar', () => {
    expectDecls('.cat-token', [
      ['display', 'flex'], ['align-items', 'center'], ['justify-content', 'space-between'], ['gap', '12px'], ['flex-wrap', 'wrap'],
      ['background', 'var(--bg)'], ['border', '1px solid var(--cat-token-border)'], ['border-radius', 'var(--r-row)'], ['padding', '10px 14px'], ['margin-bottom', '14px'],
    ]);
  });
  it('MF-19/T4: .cat-token-field is a wrapping flex row', () => {
    expectDecls('.cat-token-field', [['display', 'flex'], ['align-items', 'center'], ['gap', '10px'], ['flex-wrap', 'wrap']]);
  });
  it('MF-19/T4: .cat-token-row is a nowrap flex row', () => {
    expectDecls('.cat-token-row', [['display', 'flex'], ['align-items', 'center'], ['gap', '5px'], ['flex-wrap', 'nowrap']]);
  });
  it('MF-19/T4: .cat-token-hint is the small muted hint', () => {
    expectDecls('.cat-token-hint', [['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['line-height', '14px'], ['color', 'var(--note-ink)']]);
  });
  it('MF-19/T4: .cat-token-kept is the inline pill text', () => {
    expectDecls('.cat-token-kept', [['display', 'inline-flex'], ['align-items', 'center'], ['gap', '8px'], ['font-size', 'calc(var(--fs-body) * var(--fs-scale))'], ['color', 'var(--ctl-ink-muted)']]);
  });
  it('MF-19/T4: .cat-token-dot is a green dot', () => {
    expectDecls('.cat-token-dot', [['width', '7px'], ['height', '7px'], ['border-radius', '50%'], ['background', 'var(--kept-dot)']]);
  });
  it('MF-19/T4: .cat-token .btn-link-muted is the muted underlined link button', () => {
    expectDecls('.cat-token .btn-link-muted', [
      ['height', 'auto'], ['padding', '0'], ['border', '0'], ['background', 'transparent'], ['color', 'var(--note-ink)'],
      ['font-size', 'calc(var(--fs-small) * var(--fs-scale))'], ['text-decoration', 'underline'], ['cursor', 'pointer'],
    ]);
  });
  it('MF-19/T4: .cat-token .btn-link-muted:hover keeps the background transparent', () => {
    expectDecls('.cat-token .btn-link-muted:hover', [['color', 'var(--ink)'], ['background', 'transparent']]);
  });

  it('review fix: the open sub row label is weight 500 over the plan-sub rule', () => {
    expectDecls('.card-rows .data-table tr.plan-sub:has(.plan-editor) td:first-child', [['font-weight', '500']]);
  });

  it('MF-19/T4: the old only-child and input + button selectors are gone from app.css', () => {
    expect(css).not.toContain('.cat-token > button:only-child');
    expect(css).not.toContain('.cat-token > input + button');
  });
});
