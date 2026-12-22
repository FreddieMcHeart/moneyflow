import type { ReactNode } from 'react';

// The kit empty state: an icon, a title and one optional line.
export function EmptyState({ icon, title, line }: { icon: ReactNode; title: string; line?: string }) {
  return (
    <div className="empty-state">
      <span className="empty-icon" aria-hidden="true">
        {icon}
      </span>
      <h3 className="empty-title">{title}</h3>
      {line ? <p className="empty-line">{line}</p> : null}
    </div>
  );
}
