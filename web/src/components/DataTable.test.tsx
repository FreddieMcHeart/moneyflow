import '@testing-library/jest-dom/vitest';
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { type Column, DataTable } from './DataTable';

const COLUMNS: Column[] = [
  { key: 'name', label: 'Name' },
  { key: 'amount', label: 'Amount', align: 'right' },
  { key: 'note', label: 'Note', align: 'left' },
];
const ROWS = [
  { name: 'Food', amount: '120.50', note: 'a' },
  { name: 'Rent', amount: '500.00', note: 'b' },
];

describe('DataTable', () => {
  it('renders one th per column in order with its label', () => {
    render(<DataTable columns={COLUMNS} rows={ROWS} />);
    const ths = screen.getAllByRole('columnheader');
    expect(ths.map((t) => t.textContent)).toEqual(['Name', 'Amount', 'Note']);
  });

  it('renders one tbody tr per row', () => {
    const { container } = render(<DataTable columns={COLUMNS} rows={ROWS} />);
    expect(container.querySelectorAll('tbody tr')).toHaveLength(2);
  });

  it('renders cells in column order', () => {
    const { container } = render(<DataTable columns={COLUMNS} rows={ROWS} />);
    const first = container.querySelectorAll('tbody tr')[0] as HTMLElement;
    const cells = within(first).getAllByRole('cell');
    expect(cells.map((c) => c.textContent)).toEqual(['Food', '120.50', 'a']);
  });

  it('puts class num on th and td of a right-aligned column only', () => {
    const { container } = render(<DataTable columns={COLUMNS} rows={ROWS} />);
    const ths = screen.getAllByRole('columnheader');
    expect(ths.map((t) => t.classList.contains('num'))).toEqual([false, true, false]);
    const tds = Array.from(container.querySelectorAll('tbody tr:first-child td'));
    expect(tds.map((t) => t.classList.contains('num'))).toEqual([false, true, false]);
  });

  it('renders a ReactNode cell as given', () => {
    render(
      <DataTable
        columns={[{ key: 'x', label: 'X' }]}
        rows={[{ x: <strong data-testid="node">bold</strong> }]}
      />,
    );
    expect(screen.getByTestId('node').tagName).toBe('STRONG');
  });
});
