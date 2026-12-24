import type { ReactNode } from 'react';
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

// Stroke glyphs on a 24 grid, sized by the caller (MF-38/T7c C22: every inline icon lives in this module).
function Glyph({ size, sw = 1.75, children }: { size: number; sw?: number; children: ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={sw} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}
export const PencilIcon = ({ size = 14 }: { size?: number }) => (
  <Glyph size={size}>
    <path d="M12 20h9" />
    <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z" />
  </Glyph>
);
export const TrashIcon = ({ size }: { size: number }) => (
  <Glyph size={size}>
    <polyline points="3 6 5 6 21 6" />
    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
  </Glyph>
);
export const PlusIcon = ({ size }: { size: number }) => (
  <Glyph size={size} sw={2}>
    <line x1="12" y1="5" x2="12" y2="19" />
    <line x1="5" y1="12" x2="19" y2="12" />
  </Glyph>
);
export const CrossIcon = ({ size }: { size: number }) => (
  <Glyph size={size} sw={2}>
    <line x1="18" y1="6" x2="6" y2="18" />
    <line x1="6" y1="6" x2="18" y2="18" />
  </Glyph>
);
export const LockIcon = ({ size }: { size: number }) => (
  <Glyph size={size} sw={2}>
    <rect x="3" y="11" width="18" height="11" rx="2" />
    <path d="M7 11V7a5 5 0 0 1 10 0v4" />
  </Glyph>
);
export const NoAccessLockIcon = ({ size }: { size: number }) => (
  <Glyph size={size}>
    <path d="M5 11h14v10H5z" />
    <path d="M8 11V7a4 4 0 0 1 8 0v4" />
  </Glyph>
);
export const CalendarIcon = ({ size = 18 }: { size?: number }) => (
  <Glyph size={size}>
    <rect x="3" y="4" width="18" height="17" rx="2" />
    <path d="M16 2v4M8 2v4M3 10h18" />
  </Glyph>
);
export const CheckCircleIcon = ({ size = 18 }: { size?: number }) => (
  <Glyph size={size}>
    <circle cx="12" cy="12" r="9" />
    <path d="m8 12 3 3 5-6" />
  </Glyph>
);
export function ThemeIcon({ dark }: { dark: boolean }) {
  return (
    <Glyph size={18} sw={1.8}>
      {dark ? (
        <>
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
        </>
      ) : (
        <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
      )}
    </Glyph>
  );
}
export function SelectChevron() {
  return (
    <svg className="select-chevron" aria-hidden="true" width="10" height="6" viewBox="0 0 10 6" fill="none">
      <path d="M1 1l4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
export function SelectCheck() {
  return (
    <svg className="select-check" data-testid="select-check" aria-hidden="true" width="12" height="10" viewBox="0 0 12 10" fill="none">
      <path d="M1 5l3.5 3.5L11 1.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
