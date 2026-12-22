import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { QueryState } from './QueryState';

type Item = { name: string };

function setup(overrides: Partial<Parameters<typeof QueryState<Item[]>>[0]> = {}) {
  const refetch = vi.fn();
  const props = {
    isPending: false,
    isError: false,
    error: null,
    data: [{ name: 'Groceries' }, { name: 'Rent' }],
    refetch,
    isEmpty: (d: Item[]) => d.length === 0,
    children: (d: Item[]) => (
      <ul>
        {d.map((i) => (
          <li key={i.name}>{i.name}</li>
        ))}
      </ul>
    ),
    ...overrides,
  };
  render(<QueryState<Item[]> {...props} />);
  return { refetch };
}

describe('QueryState', () => {
  it('shows a loading indicator while pending', () => {
    setup({ isPending: true, data: undefined });
    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });

  it('shows an empty message when the data is empty', () => {
    setup({ data: [] });
    expect(screen.getByText(/nothing here yet/i)).toBeInTheDocument();
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });

  it('shows the empty message as the kit empty state', () => {
    setup({ data: [] });
    expect(screen.getByText('Nothing here yet').closest('.empty-state')).not.toBeNull();
  });

  it('shows the error message and a Retry button on error', () => {
    setup({ isError: true, error: new Error('Network down'), data: undefined });
    expect(screen.getByText(/network down/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });

  it('calls refetch exactly once when Retry is clicked', async () => {
    const { refetch } = setup({ isError: true, error: new Error('boom'), data: undefined });
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('renders children with the data when loaded', () => {
    setup();
    expect(screen.getByRole('list')).toBeInTheDocument();
    expect(screen.getByText('Groceries')).toBeInTheDocument();
    expect(screen.getByText('Rent')).toBeInTheDocument();
  });
});
