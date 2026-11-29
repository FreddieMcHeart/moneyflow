import '@testing-library/jest-dom/vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import type { CycleScreen } from '../api';
import { money } from '../format';
import cycleUah from '../mocks/cycle.json';
import { ThisCycle } from './ThisCycle';

const UAH = cycleUah as unknown as CycleScreen;

function renderDesktop() {
  return render(
    <MemoryRouter>
      <ThisCycle data={UAH} view="UAH" />
    </MemoryRouter>,
  );
}

// money() uses a narrow no-break space, which getByText's default matcher normalises away
// in the node but not in the query, so match on the exact textContent of the smallest element.
function leafText(text: string) {
  return (_: string, el: Element | null) =>
    el !== null &&
    el.textContent === text &&
    !Array.from(el.children).some((c) => c.textContent === text);
}

function panel(name: string): HTMLElement {
  const section = screen.getByRole('heading', { name }).closest('section');
  if (section === null) throw new Error('no panel for ' + name);
  return section;
}

describe('This cycle matches the MF-7 design (desktop, mock data)', () => {
  it('has the cycle heading and the dates line', () => {
    renderDesktop();
    expect(screen.getByRole('heading', { level: 1, name: 'November cycle' })).toBeInTheDocument();
    expect(screen.getByText('10 Nov – 9 Dec · day 19 of 30')).toBeInTheDocument();
  });

  it('labels the stat cards Planned and Left in plan', () => {
    renderDesktop();
    expect(screen.getByText('Planned')).toBeInTheDocument();
    expect(screen.getByText('Left in plan')).toBeInTheDocument();
  });

  it('shows left, over and paid chips and the subcategory rows in Plan vs actual', () => {
    renderDesktop();
    const p = within(panel('Plan vs actual'));
    expect(p.getByText(leafText(money('4580.00', 'UAH') + ' left'))).toBeInTheDocument();
    expect(p.getByText(leafText('over ' + money('1240.00', 'UAH')))).toBeInTheDocument();
    expect(p.getByText('paid')).toBeInTheDocument();
    expect(p.getByText('Groceries')).toBeInTheDocument();
    expect(p.getByText('Market')).toBeInTheDocument();
  });

  it('shows the spent total in the donut centre and an amount per legend row', () => {
    renderDesktop();
    const d = within(panel('Where the money went'));
    expect(d.getByText(leafText(money('46830.00', 'UAH')))).toBeInTheDocument();
    expect(d.getByText('spent')).toBeInTheDocument();
    expect(d.getByText(leafText(money('13420.00', 'UAH')))).toBeInTheDocument();
  });

  it('shows date, MCC and a View all link in To review, and no pick category control', () => {
    renderDesktop();
    const r = within(panel('To review'));
    expect(r.getByText('24 Nov')).toBeInTheDocument();
    expect(r.getByText('MCC 5411')).toBeInTheDocument();
    expect(r.getByRole('link', { name: 'View all' })).toHaveAttribute('href', '/transactions');
    expect(screen.queryByText(/pick category/i)).toBeNull();
  });
});
