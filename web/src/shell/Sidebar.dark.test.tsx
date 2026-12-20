import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { Sidebar } from './Sidebar';

beforeEach(() => {
  localStorage.clear();
});
afterEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

function setTheme(t: 'light' | 'dark') {
  localStorage.setItem('moneyflow-theme', t);
  document.documentElement.dataset.theme = t;
}

function iconOf(name: string): string | null | undefined {
  return screen.getByRole('link', { name }).querySelector('svg')?.getAttribute('data-icon');
}

function renderIt() {
  return render(
    <MemoryRouter>
      <Sidebar />
    </MemoryRouter>,
  );
}

describe('Sidebar dark markup (MF-25/T3)', () => {
  it('dark: the .logo text is "MF"', () => {
    setTheme('dark');
    const { container } = renderIt();
    expect(container.querySelector('.logo')?.textContent?.trim()).toBe('MF');
  });

  it('light: the .logo text is "MF" (MF-27/T1 row 2)', () => {
    setTheme('light');
    const { container } = renderIt();
    expect(container.querySelector('.logo')?.textContent?.trim()).toBe('MF');
  });

  it('dark: the Plan link icon is "window" and the Categories link icon is "tag"', () => {
    setTheme('dark');
    renderIt();
    expect(iconOf('Plan')).toBe('window');
    expect(iconOf('Categories')).toBe('tag');
  });

  it('light: the Plan link icon is "window" and the Categories link icon is "tag" (MF-27/T1 row 4)', () => {
    setTheme('light');
    renderIt();
    expect(iconOf('Plan')).toBe('window');
    expect(iconOf('Categories')).toBe('tag');
  });

  it('dark: the collapse button exists and is named (MF-30/T1)', () => {
    setTheme('dark');
    renderIt();
    expect(screen.queryAllByRole('button', { name: 'Collapse sidebar' })).toHaveLength(1);
  });

  it('light: the collapse button exists and is named (MF-30/T1)', () => {
    setTheme('light');
    renderIt();
    expect(screen.queryAllByRole('button', { name: 'Collapse sidebar' })).toHaveLength(1);
  });

  it('dark: the sixth link is "Accounts" to /accounts (MF-36/T3)', () => {
    setTheme('dark');
    renderIt();
    expect(screen.getAllByRole('link')).toHaveLength(6);
    expect(screen.getByRole('link', { name: 'Accounts' })).toHaveAttribute('href', '/accounts');
  });

  it('light: the sixth link is "Accounts" to /accounts (MF-36/T3)', () => {
    setTheme('light');
    renderIt();
    expect(screen.getAllByRole('link')).toHaveLength(6);
    expect(screen.getByRole('link', { name: 'Accounts' })).toHaveAttribute('href', '/accounts');
  });
});
