// Category palette: 20 presets and the shades derived from one base colour (OKLCH).
import type { CSSProperties } from 'react';

export type Shades = { lStrong: string; lOver: string; lTint: string; dBase: string; dStrong: string; dTint: string };

export const PRESETS: readonly string[] = [
  '#febec1',
  '#f7c3aa',
  '#f7e082',
  '#c4db9e',
  '#a4e2b9',
  '#8be3df',
  '#90def9',
  '#a4cdfb',
  '#d4c8fe',
  '#f7bce4',
  '#e5848c',
  '#e28c61',
  '#bba442',
  '#8ca0bb',
  '#60bb83',
  '#1abcb8',
  '#33b5da',
  '#6aa9ed',
  '#aa95e8',
  '#d686bd',
];

function oklchToHex(L: number, C: number, h: number): { hex: string; clip: boolean } {
  const hr = (h * Math.PI) / 180;
  const a = C * Math.cos(hr);
  const b = C * Math.sin(hr);
  const l_ = L + 0.3963377774 * a + 0.2158037573 * b;
  const m_ = L - 0.1055613458 * a - 0.0638541728 * b;
  const s_ = L - 0.0894841775 * a - 1.291485548 * b;
  const l = l_ ** 3;
  const m = m_ ** 3;
  const s = s_ ** 3;
  const r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s;
  const g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s;
  const bb = -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s;
  const clip = [r, g, bb].some((v) => v < -0.001 || v > 1.001);
  const f = (x: number): string => {
    let v = Math.min(1, Math.max(0, x));
    v = v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055;
    return Math.round(v * 255).toString(16).padStart(2, '0');
  };
  return { hex: '#' + f(r) + f(g) + f(bb), clip };
}

// L and C to 3 decimals, hue to a whole degree, as the board was built.
function hexToOklch(hex: string): { L: number; C: number; h: number } {
  const h = hex.replace('#', '').slice(0, 6);
  const lin = (x: number): number => {
    const c = x / 255;
    return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  };
  const [r, g, b] = [0, 2, 4].map((i) => lin(parseInt(h.slice(i, i + 2), 16)));
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return { L: +L.toFixed(3), C: +Math.hypot(A, B).toFixed(3), h: +(((Math.atan2(B, A) * 180) / Math.PI + 360) % 360).toFixed(0) };
}

// Lower chroma in 0.005 steps until the colour fits sRGB, then clamp.
function fit(L: number, C: number, h: number): string {
  let c = C;
  let r = oklchToHex(L, c, h);
  while (r.clip && c > 0.01) {
    c -= 0.005;
    r = oklchToHex(L, c, h);
  }
  return r.hex;
}

const memo = new Map<string, Shades>();

export function derive(hex: string): Shades {
  const key = hex.toLowerCase();
  const hit = memo.get(key);
  if (hit) return hit;
  const o = hexToOklch(key);
  const n = o.C < 0.02;
  const out: Shades = {
    lStrong: fit(0.48, n ? o.C : Math.min(o.C + 0.02, 0.14), o.h),
    lOver: fit(o.L - 0.16, n ? o.C : Math.min(o.C + 0.04, 0.16), o.h),
    lTint: fit(0.955, Math.min(0.025, o.C), o.h),
    dBase: fit(o.L - 0.06, o.C, o.h),
    dStrong: fit(0.93, Math.min(0.05, o.C), o.h),
    dTint: fit(0.285, Math.min(0.03, o.C), o.h),
  };
  memo.set(key, out);
  return out;
}

export function catVars(hex: string | undefined): CSSProperties {
  if (hex === undefined) return { '--cat-l': 'var(--cat-none)', '--cat-d': 'var(--cat-none)' } as CSSProperties;
  const d = derive(hex);
  return {
    '--cat-l': hex,
    '--cat-d': d.dBase,
    '--cat-over-l': d.lOver,
    '--cat-over-d': d.dStrong,
    '--cat-tint-l': d.lTint,
    '--cat-tint-d': d.dTint,
    '--cat-ink-l': d.lStrong,
    '--cat-ink-d': d.dStrong,
  } as CSSProperties;
}
