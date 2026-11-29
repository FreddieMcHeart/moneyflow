import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

beforeEach(() => {
  // no network in tests: any fetch fails
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no network in tests')));
});
afterEach(() => {
  vi.unstubAllGlobals();
});

function at(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe('App routes', () => {
  it('/months shows the headline "Coming in MF-10/T3"', () => {
    at('/months');
    expect(screen.queryByRole('heading', { name: 'Coming in MF-10/T3' })).toBeInTheDocument();
  });

  it('/plan shows the headline "Coming in MF-10/T4"', () => {
    at('/plan');
    expect(screen.queryByRole('heading', { name: 'Coming in MF-10/T4' })).toBeInTheDocument();
  });
});
