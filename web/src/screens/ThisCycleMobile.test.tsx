import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { CycleScreen } from '../api';
import { approx, money, signed } from '../format';
import cycleAll from '../mocks/cycle.ALL.json';
import cycleUah from '../mocks/cycle.json';
import { ThisCycleMobile } from './ThisCycleMobile';

function renderIn(ui: React.ReactElement) {
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
}

const UAH = cycleUah as unknown as CycleScreen;
const ALL = cycleAll as unknown as CycleScreen;

function leafText(text: string) {
  // smallest element whose whole text is exactly `text`
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent?.trim() === text &&
    !Array.from(el.children).some((c) => c.textContent?.trim() === text);
}

describe('ThisCycleMobile (given data)', () => {
  it('marks itself as the mobile layout and shows Income, Plan, Spent, Left', () => {
    const { container } = renderIn(<ThisCycleMobile data={UAH} view="UAH" />);
    expect(container.querySelector('[data-layout="mobile"]')).not.toBeNull();
    const s = UAH.stats;
    for (const v of [s.income, s.plan, s.spent, s.left]) {
      expect(screen.getAllByText(leafText(money(v, 'UAH'))).length).toBeGreaterThanOrEqual(1);
    }
  });

  it('has no donut', () => {
    renderIn(<ThisCycleMobile data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.income, 'UAH'))).length).toBeGreaterThanOrEqual(1); // positive control
    expect(screen.queryByRole('img', { name: /donut|pie|share/i })).toBeNull();
  });

  it('shows categories, Coming up and To review with signed amounts', () => {
    renderIn(<ThisCycleMobile data={UAH} view="UAH" />);
    // mobile shows the first 6 parent rows only
    for (const c of UAH.categories.slice(0, 6)) expect(screen.getAllByText(c.category).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('heading', { name: /coming up/i })).toBeInTheDocument();
    for (const t of UAH.to_review) {
      expect(screen.getByText(leafText(signed(t.amount, 'UAH')))).toBeInTheDocument();
    }
  });

  it('puts ≈ on plan figures in ALL only', () => {
    const { unmount } = renderIn(<ThisCycleMobile data={ALL} view="ALL" />);
    expect(screen.getAllByText(leafText(approx(money(ALL.stats.plan, 'ALL')))).length).toBeGreaterThanOrEqual(1);
    unmount();
    renderIn(<ThisCycleMobile data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.plan, 'UAH'))).length).toBeGreaterThanOrEqual(1); // positive control
    expect(document.body.textContent).not.toContain('≈');
  });

  it('marks a plan-only category row with the no-spending chip', () => {
    const data = { ...UAH, categories: [...UAH.categories.slice(0, 5), UAH.categories[8]] } as CycleScreen;
    const { container } = renderIn(<ThisCycleMobile data={data} view="UAH" />);
    const row = screen.getByText('Savings').closest('li') as HTMLElement;
    expect(row).toHaveTextContent('no spending yet');
    expect(container.querySelectorAll('.cchip-none')).toHaveLength(1);
  });

  it('has no write controls', () => {
    const { container } = renderIn(<ThisCycleMobile data={UAH} view="UAH" />);
    expect(screen.getAllByText(leafText(money(UAH.stats.income, 'UAH'))).length).toBeGreaterThanOrEqual(1); // positive control
    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input[type="text"], input:not([type]), textarea')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(screen.queryAllByRole('button', { name: /save|delete|edit|add/i })).toHaveLength(0);
  });
});
