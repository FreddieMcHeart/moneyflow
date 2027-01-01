import { useId, type ReactNode } from 'react';

type Head = { icon: ReactNode; title: string; lines: string[] };

export function EmptyHead({ id, icon, title, lines }: Head & { id: string }) {
  return (
    <>
      <span className="empty-icon" aria-hidden="true">
        {icon}
      </span>
      <h2 id={id} className="empty-title">
        {title}
      </h2>
      {lines.map((line) => (
        <p key={line} className="empty-line">
          {line}
        </p>
      ))}
    </>
  );
}

// The empty state of a whole page; panels use EmptyState.
export function EmptyPage({ children, ...head }: Head & { children?: ReactNode }) {
  const titleId = useId();
  return (
    <section className="panel empty-page" aria-labelledby={titleId}>
      <EmptyHead id={titleId} {...head} />
      {children}
    </section>
  );
}
