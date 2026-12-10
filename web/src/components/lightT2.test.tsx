import '@testing-library/jest-dom/vitest';
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { CategorySelect } from './CategorySelect';
import { type Column, DataTable } from './DataTable';
import { MonthSelect } from './MonthSelect';
import { SearchBox } from './SearchBox';

// MF-27/T2 (red): markup for rows 22 and 24.
describe('MF-27/T2 markup', () => {
  it('row 22: MonthSelect wraps its label text in span.field-label, text unchanged', () => {
    const { container } = render(<MonthSelect months={['2099-01']} value="2099-01" onChange={() => {}} />);
    expect(container.querySelector('label > span.field-label')?.textContent).toBe('Month');
  });

  it('row 22: CategorySelect wraps its label text in span.field-label, text unchanged', () => {
    const { container } = render(<CategorySelect categories={['Food']} value={undefined} onChange={() => {}} />);
    expect(container.querySelector('label > span.field-label')?.textContent).toBe('Category');
  });

  it('row 22: SearchBox wraps its label text in span.field-label, text unchanged', () => {
    const { container } = render(<SearchBox value="" onSubmit={() => {}} />);
    expect(container.querySelector('label > span.field-label')?.textContent).toBe('Search');
  });

  it('row 24: a Column className is put on each body td of that column only', () => {
    const cols = [
      { key: 'a', label: 'A', className: 'col-x' },
      { key: 'b', label: 'B', align: 'right', className: 'col-y' },
      { key: 'c', label: 'C' },
    ] as Column[];
    const { container } = render(<DataTable columns={cols} rows={[{ a: '1', b: '2', c: '3' }, { a: '4', b: '5', c: '6' }]} />);
    const rows = Array.from(container.querySelectorAll('tbody tr'));
    for (const tr of rows) {
      const tds = Array.from(tr.querySelectorAll('td'));
      expect(tds[0]?.classList.contains('col-x')).toBe(true);
      expect(tds[1]?.classList.contains('col-y')).toBe(true);
      expect(tds[1]?.classList.contains('num')).toBe(true);
      expect(tds[2]?.className).not.toMatch(/col-/);
    }
  });
});
