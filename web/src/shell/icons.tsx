import type { ReactNode } from 'react';
import { useTheme } from '../theme';

type IconProps = { size: number; sw: number; children: ReactNode; dataIcon?: string };

function Icon({ size, sw, children, dataIcon }: IconProps) {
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
      data-icon={dataIcon}
    >
      {children}
    </svg>
  );
}

export type NavIconName = 'cycle' | 'months' | 'transactions' | 'plan' | 'categories';

// Paths copied from this-cycle.html (sidebar) and mobile-this-cycle.html (tab bar).
// In dark, Plan and Categories take the Juice dark-page icons "window" and "tag" (MF-25/T3); light keeps its own.
export function NavIcon({ name }: { name: NavIconName }) {
  const [theme] = useTheme();
  const dark = theme === 'dark';
  if (dark && name === 'plan') {
    return (
      <Icon size={18} sw={1.8} dataIcon="window">
        <rect x="3" y="3" width="18" height="18" rx="2" />
        <path d="M3 9h18M9 21V9" />
      </Icon>
    );
  }
  if (dark && name === 'categories') {
    return (
      <Icon size={18} sw={1.8} dataIcon="tag">
        <path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z" />
        <path d="M7 7h.01" />
      </Icon>
    );
  }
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
