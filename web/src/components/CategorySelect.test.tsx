import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { CategorySelect } from './CategorySelect';

const CATS = ['Food', 'Rent'];

describe('CategorySelect', () => {
  it('lists All categories first, then each category', () => {
    render(<CategorySelect categories={CATS} value={undefined} onChange={() => {}} />);
    screen.getByRole('combobox', { name: 'Category' });
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'All categories',
      'Food',
      'Rent',
    ]);
  });

  it('selects All categories when value is undefined', () => {
    render(<CategorySelect categories={CATS} value={undefined} onChange={() => {}} />);
    const option = screen.getByRole('option', { name: 'All categories' }) as HTMLOptionElement;
    expect(option.selected).toBe(true);
  });

  it('selects the given category', () => {
    render(<CategorySelect categories={CATS} value="Rent" onChange={() => {}} />);
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveValue('Rent');
  });

  it('calls onChange with the chosen category', async () => {
    const onChange = vi.fn();
    render(<CategorySelect categories={CATS} value={undefined} onChange={onChange} />);
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Category' }), 'Food');
    expect(onChange).toHaveBeenCalledWith('Food');
  });

  it('calls onChange(undefined) when All categories is chosen', async () => {
    const onChange = vi.fn();
    render(<CategorySelect categories={CATS} value="Food" onChange={onChange} />);
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Category' }),
      'All categories',
    );
    expect(onChange).toHaveBeenCalledWith(undefined);
  });
});
