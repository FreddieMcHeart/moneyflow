import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// jsdom applies no stylesheets and has no scroll timelines, so the rule text is asserted. The scroll itself is checked in a browser.
const css: string = readFileSync('src/styles/app.css', 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const norm = (s: string) => s.replace(/\s+/g, ' ').trim();

// The text between the braces that open after `head`, or '' when there is no such block.
function block(text: string, head: string): string {
  const at = text.indexOf(head);
  if (at < 0) return '';
  const open = text.indexOf('{', at);
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === '{') depth++;
    else if (text[i] === '}' && --depth === 0) return text.slice(open + 1, i);
  }
  return '';
}

const PLAN = '[aria-labelledby="plan-ahead"]';
const SUPPORTS = '@supports (animation-timeline: view())';
const pin = block(css, SUPPORTS);
const rule = (selector: string) => norm(block(pin, selector + ' {'));

describe('Plan months row stays in view', () => {
  it('the table wrapper names a timeline that follows the page scroll', () => {
    expect(rule(PLAN + ' .data-table-wrap')).toContain('view-timeline: --plan-table block;');
  });

  it('the header moves down 1px for every 1px the table goes above the window, from the header row on', () => {
    expect(norm(block(pin, '@keyframes plan-head-pin'))).toBe('to { transform: translateY(20000px); }');
    const th = rule(PLAN + ' .data-table thead th');
    expect(th).toContain('animation: plan-head-pin linear both;');
    expect(th).toContain('animation-timeline: --plan-table;');
    // no border-spacing above the header row, so the pin starts at once
    expect(th).toContain('animation-range: exit-crossing 0px exit-crossing 20000px;');
    // the shorthand resets the timeline, so it has to come first
    expect(th.indexOf('animation:')).toBeLessThan(th.indexOf('animation-timeline:'));
  });

  it('the animation has a length: Firefox skips a scroll animation of 0s', () => {
    const th = rule(PLAN + ' .data-table thead th');
    expect(th).toContain('animation-duration: 1ms;');
    expect(th.indexOf('animation:')).toBeLessThan(th.indexOf('animation-duration:'));
  });

  it('the header has a solid background and lies over the rows, the Category corner over both', () => {
    const th = rule(PLAN + ' .data-table thead th');
    expect(th).toContain('background: var(--plan-under);');
    expect(th).toContain('z-index: 2;');
    expect(rule(PLAN + ' .data-table thead th:not(:first-child)')).toBe('position: relative;');
    expect(rule(PLAN + ' .data-table thead th:first-child')).toBe('z-index: 3;');
  });

  it('a browser with no scroll timelines never gets the animation: it would end 20000px down', () => {
    expect(pin).not.toBe('');
    expect(css.split('plan-head-pin')).toHaveLength(3);
    expect(pin.split('plan-head-pin')).toHaveLength(3);
  });

  it('a control that gets the focus scrolls clear of the header', () => {
    expect(norm(block(css, PLAN + ' .data-table tbody :is(button, input) {'))).toBe('scroll-margin-top: calc(var(--s8) + var(--s6));');
  });

  it('the Plan table gets no vertical scroll of its own', () => {
    const rules = css.split('}').filter((r) => r.includes(PLAN) && r.includes('.data-table-wrap'));
    expect(rules.length).toBeGreaterThan(0);
    for (const r of rules) expect(r).not.toMatch(/overflow|height/);
  });
});
