import '@testing-library/jest-dom/vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { pickOption } from '../test/select';
import { MonthSelect } from './MonthSelect';

const MONTHS = ['2099-03', '2099-02', '2099-01'];

describe('MonthSelect', () => {
  it('has a select named Month with one option per month in order, value selected', async () => {
    render(<MonthSelect months={MONTHS} value="2099-02" onChange={() => {}} />);
    const select = screen.getByRole('combobox', { name: 'Month' });
    expect(select).toHaveTextContent(/^\s*2099-02\s*$/);
    await userEvent.click(select);
    const options = within(screen.getByRole('listbox')).getAllByRole('option');
    expect(options.map((o) => o.textContent)).toEqual(MONTHS);
  });

  it('calls onChange with the chosen month', async () => {
    const onChange = vi.fn();
    render(<MonthSelect months={MONTHS} value="2099-02" onChange={onChange} />);
    await pickOption(userEvent, screen.getByRole('combobox', { name: 'Month' }), '2099-01');
    expect(onChange).toHaveBeenCalledWith('2099-01');
  });
});
