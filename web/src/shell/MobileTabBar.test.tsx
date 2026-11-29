import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { MobileTabBar } from './MobileTabBar';

const EXPECTED = [
  { name: 'Cycle', href: '/' },
  { name: 'Months', href: '/months' },
  { name: 'Money', href: '/transactions' },
  { name: 'Plan', href: '/plan' },
  { name: 'Categories', href: '/categories' },
];

describe('MobileTabBar', () => {
  it('is a navigation landmark with exactly 5 links to the 5 routes', () => {
    render(
      <MemoryRouter>
        <MobileTabBar />
      </MemoryRouter>,
    );
    const nav = screen.queryByRole('navigation');
    expect(nav).toBeInTheDocument();
    const links = within(nav!).getAllByRole('link');
    expect(links).toHaveLength(5);
    expect(links.map((l) => l.getAttribute('href'))).toEqual(EXPECTED.map((e) => e.href));
  });

  it('names the links as in the design', () => {
    render(
      <MemoryRouter>
        <MobileTabBar />
      </MemoryRouter>,
    );
    for (const { name, href } of EXPECTED) {
      expect(screen.queryByRole('link', { name })).toHaveAttribute('href', href);
    }
  });
});
