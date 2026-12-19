import { Fragment, type ReactNode } from 'react';

export interface Column {
  key: string;
  label: string;
  align?: 'left' | 'right';
  className?: string;
}

export function DataTable(props: {
  columns: Column[];
  rows: Record<string, ReactNode>[];
  label?: string;
  onRowClick?: (index: number) => void;
  detail?: (index: number) => ReactNode;
}) {
  const { columns, rows, label = 'Data table', onRowClick, detail } = props;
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
          {rows.map((row, i) => {
            const extra = detail?.(i);
            return (
              <Fragment key={i}>
                <tr onClick={onRowClick ? () => onRowClick(i) : undefined} className={onRowClick ? 'row-click' : undefined}>
                  {columns.map((c) => (
                    <td key={c.key} className={tdCls(c)}>
                      {row[c.key]}
                    </td>
                  ))}
                </tr>
                {extra ? (
                  <tr className="row-detail">
                    <td colSpan={columns.length}>{extra}</td>
                  </tr>
                ) : null}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
