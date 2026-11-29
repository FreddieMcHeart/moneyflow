import type { ReactNode } from 'react';

type IconProps = { size: number; sw: number; children: ReactNode };

function Icon({ size, sw, children }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={sw}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

export type NavIconName = 'cycle' | 'months' | 'transactions' | 'plan' | 'categories';

// Paths copied from this-cycle.html (sidebar) and mobile-this-cycle.html (tab bar).
export function NavIcon({ name }: { name: NavIconName }) {
  return (
    <Icon size={18} sw={1.8}>
      {name === 'cycle' ? (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </>
      ) : null}
      {name === 'months' ? (
        <>
          <rect x="3" y="5" width="18" height="16" rx="3" />
          <path d="M3 10h18M8 3v4M16 3v4" />
        </>
      ) : null}
      {name === 'transactions' ? <path d="M4 7h16M4 12h16M4 17h10" /> : null}
      {name === 'plan' ? <path d="M4 19V9M10 19V5M16 19v-7M22 19H2" /> : null}
      {name === 'categories' ? (
        <>
          <rect x="3" y="3" width="7" height="7" rx="2" />
          <rect x="14" y="3" width="7" height="7" rx="2" />
          <rect x="3" y="14" width="7" height="7" rx="2" />
          <rect x="14" y="14" width="7" height="7" rx="2" />
        </>
      ) : null}
    </Icon>
  );
}

export type CardIconName = 'income' | 'planned' | 'spent' | 'left' | 'pie' | 'alert' | 'calendar';

// Paths copied from this-cycle.html (stat cards and panel headers).
export function CardIcon({ name, size }: { name: CardIconName; size: number }) {
  return (
    <Icon size={size} sw={1.7}>
      {name === 'income' ? <path d="M12 19V5M5 12l7 7 7-7" /> : null}
      {name === 'planned' ? (
        <>
          <circle cx="12" cy="12" r="9" />
          <circle cx="12" cy="12" r="4" />
        </>
      ) : null}
      {name === 'spent' ? (
        <>
          <rect x="2" y="5" width="20" height="14" rx="2" />
          <path d="M2 10h20" />
        </>
      ) : null}
      {name === 'left' ? (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </>
      ) : null}
      {name === 'pie' ? <path d="M21 12A9 9 0 1 1 12 3v9z" /> : null}
      {name === 'alert' ? (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 8v4M12 16h.01" />
        </>
      ) : null}
      {name === 'calendar' ? (
        <>
          <rect x="3" y="5" width="18" height="16" rx="2" />
          <path d="M16 3v4M8 3v4M3 11h18" />
        </>
      ) : null}
    </Icon>
  );
}
