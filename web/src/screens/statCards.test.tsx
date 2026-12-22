import { render, screen } from '@testing-library/react';
import { expect, test } from 'vitest';
import type { CycleScreen } from '../api';
import cycle from '../mocks/cycle.json';
import { StatCards } from './cyclePanels';

function withDeposits(count: number): CycleScreen {
  const data = cycle as unknown as CycleScreen;
  return { ...data, stats: { ...data.stats, income_count: count } };
}

test.each([
  [1, false, '1 deposit so far'],
  [1, true, '1 deposit'],
  [2, false, '2 deposits so far'],
  [2, true, '2 deposits'],
])('income card with %i deposits, mobile %s, says "%s"', (count, mobile, text) => {
  render(<StatCards data={withDeposits(count)} view="UAH" mobile={mobile} />);
  expect(screen.getByText(text)).toBeInTheDocument();
});

test('spent card keeps its caption line when there is no plan', () => {
  const data = withDeposits(1);
  const { container } = render(
    <StatCards data={{ ...data, stats: { ...data.stats, spent_pct_of_plan: null } }} view="USD" />,
  );
  expect(container.querySelector('.stat-spent .scard-cap')).not.toBeNull();
});
