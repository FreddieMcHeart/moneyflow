import type { ReactNode } from 'react';

export interface Column {
  key: string;
  label: string;
  align?: 'left' | 'right';
  className?: string;
}

export function DataTable(props: { columns: Column[]; rows: Record<string, ReactNode>[]; label?: string }) {
  const { columns, rows, label = 'Data table' } = props;
  const cls = (c: Column) => (c.align === 'right' ? 'num' : undefined);
  const tdCls = (c: Column) => [cls(c), c.className].filter(Boolean).join(' ') || undefined;
  return (
    <div className="data-table-wrap" tabIndex={0} role="region" aria-label={label}>
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={cls(c)}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c.key} className={tdCls(c)}>
                  {row[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
