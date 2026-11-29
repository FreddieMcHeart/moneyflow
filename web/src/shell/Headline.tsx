export type HeadlineProps = {
  title: string;
  sub?: string;
};

export function Headline({ title, sub }: HeadlineProps) {
  return (
    <header className="headline">
      <h1>{title}</h1>
      {sub ? <p className="headline-sub">{sub}</p> : null}
    </header>
  );
}
