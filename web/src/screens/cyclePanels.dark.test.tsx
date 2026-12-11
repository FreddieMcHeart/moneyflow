import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { CycleScreen } from '../api';
import cycleMock from '../mocks/cycle.json';
import { CategoriesPanel, ToReviewPanel } from './cyclePanels';

const BASE = cycleMock as unknown as CycleScreen;

function panelWith(mcc: string | null): CycleScreen {
  const row = { ...BASE.to_review[0], mcc } as CycleScreen['to_review'][number];
  return { ...BASE, to_review: [row] };
}

function renderPanel(mcc: string | null) {
  return render(
    <MemoryRouter>
      <ToReviewPanel data={panelWith(mcc)} view="UAH" />
    </MemoryRouter>,
  );
}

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

describe('To review panel MCC chip (MF-25/T3)', () => {
  it('dark, mcc 5411: an .mcc-chip with text "MCC 5411"', () => {
    setTheme('dark');
    const { container } = renderPanel('5411');
    const chip = container.querySelector('.mcc-chip');
    expect(chip).not.toBeNull();
    expect(chip).toHaveTextContent('MCC 5411');
  });

  it('dark, mcc null: an .mcc-chip with text "MCC none"', () => {
    setTheme('dark');
    const { container } = renderPanel(null);
    const chip = container.querySelector('.mcc-chip');
    expect(chip).not.toBeNull();
    expect(chip).toHaveTextContent('MCC none');
  });

  it('light, mcc null: the same .mcc-chip "MCC none" as dark, no .mcc-none (MF-29/T4 V13)', () => {
    setTheme('light');
    const { container } = renderPanel(null);
    expect(container.querySelector('.review-row .mcc-chip')).toHaveTextContent('MCC none');
    expect(container.querySelector('.mcc-none')).toBeNull();
  });

  it('light, mcc 5411: an .mcc-chip "MCC 5411" as in dark, no plain muted line (MF-29/T4 V13)', () => {
    setTheme('light');
    const { container } = renderPanel('5411');
    expect(container.querySelector('.review-row .mcc-chip')).toHaveTextContent('MCC 5411');
    expect(container.querySelector('.review-row .muted.small')?.textContent ?? '').not.toContain('MCC');
  });
});

describe('MF-25/T5', () => {
  it('dark: the "View all" link has class panel-link', () => {
    setTheme('dark');
    renderPanel('5411');
    expect(screen.getByRole('link', { name: 'View all' })).toHaveClass('panel-link');
  });

  function mobileL2(): string {
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <CategoriesPanel data={BASE} view="UAH" mobile />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    return container.querySelector('li.cat-stripe .l2')?.textContent ?? '';
  }

  it('dark: phone category row shows "/" instead of "of"', () => {
    setTheme('dark');
    const t = mobileL2();
    expect(t).toMatch(/\s\/\s/);
    expect(t).not.toMatch(/\bof\b/);
  });

  it('light: phone category row shows " / " instead of "of" (MF-27/T1 row 15)', () => {
    setTheme('light');
    const t = mobileL2();
    expect(t).toMatch(/\s\/\s/);
    expect(t).not.toMatch(/\bof\b/);
  });
});
