import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { ThemeToggle } from './ThemeToggle';

beforeEach(() => {
  localStorage.clear();
  document.documentElement.dataset.theme = 'light';
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no network in tests')));
});
afterEach(() => {
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.theme;
});

describe('ThemeToggle', () => {
  it('in light it is a button named "Dark theme", not pressed, with the test id', () => {
    render(<ThemeToggle />);
    const b = screen.getByRole('button', { name: 'Dark theme' });
    expect(b).toHaveAttribute('aria-pressed', 'false');
    expect(b).toHaveAttribute('data-testid', 'theme-toggle');
  });

  it('a click sets html data-theme=dark, renames to "Light theme" and presses', async () => {
    render(<ThemeToggle />);
    await userEvent.click(screen.getByRole('button', { name: 'Dark theme' }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    const b = screen.getByRole('button', { name: 'Light theme' });
    expect(b).toHaveAttribute('aria-pressed', 'true');
  });

  it("App's Shell renders two theme toggles, one per container: .sidebar .brand and header.topbar (MF-29/T3)", () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getAllByTestId('theme-toggle')).toHaveLength(2);
    expect(document.querySelectorAll('.sidebar .brand [data-testid="theme-toggle"]')).toHaveLength(1);
    expect(document.querySelectorAll('header.topbar [data-testid="theme-toggle"]')).toHaveLength(1);
  });

  it('above 639px the toggle sits in the sidebar brand row, after the brand name (MF-29/T3)', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    const brand = document.querySelector('.sidebar .brand');
    expect(brand, 'no .sidebar .brand').not.toBeNull();
    const toggle = brand!.querySelector('[data-testid="theme-toggle"]');
    expect(toggle, 'no toggle inside .sidebar .brand').not.toBeNull();
    expect(brand!.textContent).toContain('MoneyFlow');
    expect(brand!.lastElementChild).toBe(toggle!.closest('.segmented')); // MF-38/T6: the toggle sits in .segmented
    expect(brand!.querySelector('.logo')).not.toBeNull();
  });

  it('the sidebar toggle flips the theme like the top bar one (MF-29/T3)', async () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    const toggle = document.querySelector('.sidebar .brand [data-testid="theme-toggle"]') as HTMLElement | null;
    expect(toggle, 'no toggle inside .sidebar .brand').not.toBeNull();
    await userEvent.click(toggle!);
    expect(document.documentElement.dataset.theme).toBe('dark');
  });

  it('the theme toggle sits in the top bar, first in main, with the brand', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    const phoneToggle = document.querySelector('header.topbar [data-testid="theme-toggle"]');
    expect(phoneToggle).not.toBeNull();
    const header = phoneToggle!.closest('header.topbar');
    expect(header).not.toBeNull();
    const main = header!.parentElement;
    expect(main).toBe(document.querySelector('main.main'));
    expect(main!.firstElementChild).toBe(header);
    expect(header!.querySelector('.logo')).not.toBeNull();
    expect(header!.textContent).toContain('MoneyFlow');
  });
});
