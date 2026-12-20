import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { MobileTabBar } from './MobileTabBar';

const EXPECTED = [
  { name: 'This cycle', href: '/' },
  { name: 'Months', href: '/months' },
  { name: 'Transactions', href: '/transactions' },
  { name: 'Plan', href: '/plan' },
  { name: 'Categories', href: '/categories' },
  { name: 'Accounts', href: '/accounts' },
];

describe('MobileTabBar', () => {
  it('is a navigation landmark with exactly 6 links to the 6 routes', () => {
    render(
      <MemoryRouter>
        <MobileTabBar />
      </MemoryRouter>,
    );
    const nav = screen.queryByRole('navigation');
    expect(nav).toBeInTheDocument();
    const links = within(nav!).getAllByRole('link');
    expect(links).toHaveLength(6);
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
  it('carries the chosen ?currency= on every link', () => {
    render(
      <MemoryRouter initialEntries={['/months?month=2026-12&currency=USD']}>
        <MobileTabBar />
      </MemoryRouter>,
    );
    const links = within(screen.getByRole('navigation')).getAllByRole('link');
    expect(links.map((l) => l.getAttribute('href'))).toEqual(EXPECTED.map((e) => `${e.href}?currency=USD`));
  });

  it('adds nothing for an unknown currency value', () => {
    render(
      <MemoryRouter initialEntries={['/?currency=EUR']}>
        <MobileTabBar />
      </MemoryRouter>,
    );
    const links = within(screen.getByRole('navigation')).getAllByRole('link');
    expect(links.map((l) => l.getAttribute('href'))).toEqual(EXPECTED.map((e) => e.href));
  });
});
