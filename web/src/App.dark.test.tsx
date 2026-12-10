import '@testing-library/jest-dom/vitest';
import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no network in tests')));
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

function setTheme(t: 'light' | 'dark') {
  localStorage.setItem('moneyflow-theme', t);
  document.documentElement.dataset.theme = t;
}

function topbarLogo(): string | undefined {
  render(
    <MemoryRouter initialEntries={['/']}>
      <App />
    </MemoryRouter>,
  );
  return document.querySelector('header.topbar .logo')?.textContent?.trim();
}

describe('App top bar brand (MF-25/T3)', () => {
  it('dark: the top bar brand .logo text is "MF"', () => {
    setTheme('dark');
    expect(topbarLogo()).toBe('MF');
  });

  it('light: the top bar brand .logo text is "MF" (MF-27/T1 row 2)', () => {
    setTheme('light');
    expect(topbarLogo()).toBe('MF');
  });
});
