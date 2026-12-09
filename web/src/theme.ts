export type Theme = 'light' | 'dark';

// MF-25/T2 RED stub: nothing implemented yet.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function initialTheme(_stored: string | null, _prefersDark: boolean): Theme {
  return 'light';
}

export function useTheme(): [Theme, (t: Theme) => void] {
  return ['light', () => {}];
}
