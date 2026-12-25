import '@testing-library/jest-dom/vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { stubMedia, stubSalaryApi, waiting } from './test/salary';

// MF-52/T3, behaviour 8: the number on Transactions counts waiting salaries too.

beforeEach(() => {
  localStorage.clear();
  stubMedia(false);
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

function mount(toReview: number, waits: number) {
  stubSalaryApi({
    meta: { to_review_count: toReview, waiting_salaries: Array.from({ length: waits }, (_, i) => waiting('s' + i)) },
  });
  render(
    <MemoryRouter initialEntries={['/categories']}>
      <App />
    </MemoryRouter>,
  );
}

const link = (nav: 'Main' | 'Tabs') =>
  within(screen.getByRole('navigation', { name: nav })).getByRole('link', { name: /Transactions/ });

describe('the number on Transactions', () => {
  it('open sidebar: rows to review and waiting salaries together', async () => {
    mount(3, 2);
    await waitFor(() => expect(link('Main').querySelector('.cnt')?.textContent).toBe('5'));
  });

  it('collapsed sidebar: the same number in words', async () => {
    mount(3, 2);
    const toggle = await screen.findByRole('button', { name: 'Collapse sidebar' });
    toggle.click();
    await waitFor(() => expect(link('Main')).toHaveAccessibleName(/5 to review/));
  });

  it('tab bar: the same number', async () => {
    mount(3, 2);
    await waitFor(() => expect(link('Tabs').querySelector('.tab-dot')?.textContent).toBe('5'));
  });

  it('waiting salaries alone give a number', async () => {
    mount(0, 1);
    await waitFor(() => expect(link('Main').querySelector('.cnt')?.textContent).toBe('1'));
    expect(link('Tabs').querySelector('.tab-dot')?.textContent).toBe('1');
  });
});
