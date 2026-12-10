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

  it('light: the .logo text is "m"', () => {
    setTheme('light');
    const { container } = renderIt();
    expect(container.querySelector('.logo')?.textContent?.trim()).toBe('m');
  });

  it('dark: the Plan link icon is "window" and the Categories link icon is "tag"', () => {
    setTheme('dark');
    renderIt();
    expect(iconOf('Plan')).toBe('window');
    expect(iconOf('Categories')).toBe('tag');
  });

  it('light: neither data-icon value is present', () => {
    setTheme('light');
    renderIt();
    expect(iconOf('Plan')).not.toBe('window');
    expect(iconOf('Categories')).not.toBe('tag');
    expect(document.querySelector('[data-icon="window"]')).toBeNull();
    expect(document.querySelector('[data-icon="tag"]')).toBeNull();
  });
});
