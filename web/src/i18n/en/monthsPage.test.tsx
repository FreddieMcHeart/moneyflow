import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { monthsPage } from './monthsPage';

describe('months page texts', () => {
  it.each([
    [0, '0 cycles'],
    [1, '1 cycles'],
    [2, '2 cycles'],
    [5, '5 cycles'],
  ])('counts the cycles: %i', (count, words) => {
    expect(monthsPage.cycles(count)).toBe(words);
    expect(monthsPage.range(count, '2026-01', '2026-05')).toBe(`${words} · 2026-01 – 2026-05`);
  });

  it.each([0, 1, 2, 5])('counts the days left: %i', (count) => {
    const { container } = render(<p>{monthsPage.daysLeft(count, (unit) => <span>{unit}</span>)}</p>);
    expect(container.innerHTML).toBe(`<p>${count}<span> days left</span></p>`);
  });
});
