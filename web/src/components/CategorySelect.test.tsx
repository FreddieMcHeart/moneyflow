import '@testing-library/jest-dom/vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { pickOption } from '../test/select';
import { CategorySelect } from './CategorySelect';

const CATS = ['Food', 'Rent'];

describe('CategorySelect', () => {
  it('lists All categories first, then each category', async () => {
    render(<CategorySelect categories={CATS} value={undefined} onChange={() => {}} />);
    await userEvent.click(screen.getByRole('combobox', { name: 'Category' }));
    expect(
      within(screen.getByRole('listbox'))
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['All categories', 'Food', 'Rent']);
  });

  it('selects All categories when value is undefined', async () => {
    render(<CategorySelect categories={CATS} value={undefined} onChange={() => {}} />);
    const trigger = screen.getByRole('combobox', { name: 'Category' });
    expect(trigger).toHaveTextContent(/^\s*All categories\s*$/);
    await userEvent.click(trigger);
    expect(within(screen.getByRole('listbox')).getByRole('option', { name: 'All categories' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });

  it('selects the given category', () => {
    render(<CategorySelect categories={CATS} value="Rent" onChange={() => {}} />);
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent(/^\s*Rent\s*$/);
  });

  it('calls onChange with the chosen category', async () => {
    const onChange = vi.fn();
    render(<CategorySelect categories={CATS} value={undefined} onChange={onChange} />);
    await pickOption(userEvent, screen.getByRole('combobox', { name: 'Category' }), 'Food');
    expect(onChange).toHaveBeenCalledWith('Food');
  });

  it('calls onChange(undefined) when All categories is chosen', async () => {
    const onChange = vi.fn();
    render(<CategorySelect categories={CATS} value="Food" onChange={onChange} />);
    await pickOption(userEvent, screen.getByRole('combobox', { name: 'Category' }), 'All categories');
    expect(onChange).toHaveBeenCalledWith(undefined);
  });
});
