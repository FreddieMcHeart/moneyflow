import type { ReactNode } from 'react';

export interface Column {
  key: string;
  label: string;
  align?: 'left' | 'right';
}

export function DataTable(props: { columns: Column[]; rows: Record<string, ReactNode>[] }) {
  void props;
  return null;
}
