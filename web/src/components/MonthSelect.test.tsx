import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { MonthSelect } from './MonthSelect';

const MONTHS = ['2099-03', '2099-02', '2099-01'];

describe('MonthSelect', () => {
  it('has a select named Month with one option per month in order, value selected', () => {
    render(<MonthSelect months={MONTHS} value="2099-02" onChange={() => {}} />);
    const select = screen.getByRole('combobox', { name: 'Month' });
    const options = screen.getAllByRole('option');
    expect(options.map((o) => o.textContent)).toEqual(MONTHS);
    expect(select).toHaveValue('2099-02');
  });

  it('calls onChange with the chosen month', async () => {
    const onChange = vi.fn();
    render(<MonthSelect months={MONTHS} value="2099-02" onChange={onChange} />);
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Month' }), '2099-01');
    expect(onChange).toHaveBeenCalledWith('2099-01');
  });
});
