import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { SearchBox } from './SearchBox';

describe('SearchBox', () => {
  it('is a searchbox named Search inside a form', () => {
    render(<SearchBox value="" onSubmit={() => {}} />);
    const box = screen.getByRole('searchbox', { name: 'Search' });
    expect(box.closest('form')).not.toBeNull();
  });

  it('does not call onSubmit while typing', async () => {
    const onSubmit = vi.fn();
    render(<SearchBox value="" onSubmit={onSubmit} />);
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search' }), 'cof');
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('calls onSubmit once with the typed text on Enter', async () => {
    const onSubmit = vi.fn();
    render(<SearchBox value="" onSubmit={onSubmit} />);
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search' }), 'coffee{Enter}');
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith('coffee');
  });

  it('submits an empty string when the text is empty', async () => {
    const onSubmit = vi.fn();
    render(<SearchBox value="" onSubmit={onSubmit} />);
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search' }), '{Enter}');
    expect(onSubmit).toHaveBeenCalledWith('');
  });
});
