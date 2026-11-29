import '@testing-library/jest-dom/vitest';
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { ComingUp as ComingUpItem } from '../api';
import { approx, money } from '../format';
import { ComingUp } from './ComingUp';

function leafText(text: string) {
  // smallest element whose whole text is exactly `text`
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent?.trim() === text &&
    !Array.from(el.children).some((c) => c.textContent?.trim() === text);
}

const ITEMS: ComingUpItem[] = [
  { category: 'Housing', subcategory: null, plan: '500.00', spent: '100.00', left: '400.00' },
  { category: 'Fun', subcategory: 'Cinema', plan: '1234.50', spent: '0.00', left: '1234.50' },
  { category: 'Health', subcategory: null, plan: '80.00', spent: '10.00', left: '70.00' },
];

describe('ComingUp', () => {
  it('renders one list row per item with its name and formatted plan amount', () => {
    render(<ComingUp items={ITEMS} view="UAH" />);
    const rows = screen.getAllByRole('listitem');
    expect(rows).toHaveLength(ITEMS.length);
    const names = ['Housing', 'Cinema', 'Health']; // subcategory when present, else category
    ITEMS.forEach((item, i) => {
      const row = rows[i] as HTMLElement;
      expect(within(row).getByText(names[i] as string)).toBeInTheDocument();
      expect(within(row).getByText(leafText(money(item.plan, 'UAH')))).toBeInTheDocument();
    });
  });

  it('formats in dollars in the USD view', () => {
    render(<ComingUp items={ITEMS} view="USD" />);
    const first = screen.getAllByRole('listitem')[0] as HTMLElement;
    expect(within(first).getByText(leafText(money('500.00', 'USD')))).toBeInTheDocument();
  });

  it('puts a leading ≈ on every plan figure in ALL and not in UAH', () => {
    const { unmount } = render(<ComingUp items={ITEMS} view="ALL" />);
    for (const item of ITEMS) {
      expect(screen.getByText(leafText(approx(money(item.plan, 'ALL'))))).toBeInTheDocument();
    }
    unmount();
    render(<ComingUp items={ITEMS} view="UAH" />);
    expect(screen.getAllByRole('listitem')).toHaveLength(ITEMS.length); // positive control
    expect(document.body.textContent).not.toContain('≈');
  });
});
