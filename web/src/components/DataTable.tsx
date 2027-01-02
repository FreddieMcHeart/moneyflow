import { Fragment, type ReactNode } from 'react';
import { useTexts } from '../i18n';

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
  isRowClickable?: (index: number) => boolean; // default: every row; a row that cannot act is not a focusable dead button
  detail?: (index: number) => ReactNode;
}) {
  const t = useTexts();
  const { columns, rows, label = t.common.dataTable, onRowClick, isRowClickable, detail } = props;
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
            const clickable = onRowClick !== undefined && (isRowClickable?.(i) ?? true);
            return (
              <Fragment key={i}>
                <tr
                  onClick={clickable ? () => onRowClick(i) : undefined}
                  className={[clickable && 'row-click', extra && 'is-selected'].filter(Boolean).join(' ') || undefined}
                  tabIndex={clickable ? 0 : undefined}
                  role={clickable ? 'button' : undefined}
                  onKeyDown={
                    clickable
                      ? (e) => {
                          // only the row itself: a key inside a button or input in the row keeps its own meaning
                          if (e.target !== e.currentTarget || (e.key !== 'Enter' && e.key !== ' ')) return;
                          e.preventDefault();
                          onRowClick(i);
                        }
                      : undefined
                  }
                >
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
