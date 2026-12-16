// MF-32/T1 stub: the exported shape only, so the red tests fail by assertion. Replaced in the green step.
import type { CSSProperties } from 'react';

export type Shades = { lStrong: string; lOver: string; lTint: string; dBase: string; dStrong: string; dTint: string };

export const PRESETS: readonly string[] = [];

export function derive(_hex: string): Shades {
  return { lStrong: '', lOver: '', lTint: '', dBase: '', dStrong: '', dTint: '' };
}

export function catVars(_hex: string | undefined): CSSProperties {
  return {};
}
