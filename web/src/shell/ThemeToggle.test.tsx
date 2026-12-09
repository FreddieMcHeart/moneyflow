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

  it("App's Shell renders exactly one theme toggle (rendered App, as App.test.tsx does)", () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getAllByTestId('theme-toggle')).toHaveLength(1);
  });

  it('the theme toggle sits in the top bar, first in main, with the brand', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <App />
      </MemoryRouter>,
    );
    const toggles = screen.getAllByTestId('theme-toggle');
    expect(toggles).toHaveLength(1);
    const header = toggles[0].closest('header.topbar');
    expect(header).not.toBeNull();
    const main = header!.parentElement;
    expect(main).toBe(document.querySelector('main.main'));
    expect(main!.firstElementChild).toBe(header);
    expect(header!.querySelector('.logo')).not.toBeNull();
    expect(header!.textContent).toContain('MoneyFlow');
  });
});
