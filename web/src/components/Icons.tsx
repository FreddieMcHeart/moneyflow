// Small inline svg glyphs shared by the screens (MF-38/T8 C22). aria-hidden: the text next to them carries the meaning.
const base = { width: 10, height: 10, viewBox: '0 0 10 10', fill: 'none', 'aria-hidden': true } as const;
const stroke = { stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;

export function ChevronRight({ className }: { className?: string }) {
  return (
    <svg className={className ?? 'glyph'} {...base}>
      <path d="M3.5 1l4 4-4 4" {...stroke} />
    </svg>
  );
}

export function ChevronDown({ className }: { className?: string }) {
  return (
    <svg className={className ?? 'glyph'} {...base}>
      <path d="M1 3l4 4 4-4" {...stroke} />
    </svg>
  );
}

export function ArrowRight({ className }: { className?: string }) {
  return (
    <svg className={className ?? 'glyph'} {...base}>
      <path d="M1 5h8M6 2l3 3-3 3" {...stroke} />
    </svg>
  );
}
