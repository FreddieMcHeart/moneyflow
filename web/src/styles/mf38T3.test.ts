import { describe, expect, it } from 'vitest';
// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';

// MF-38/T3: tokens (type scale, donut gap, accent tint, review highlight) and the app.css font-size rule.
// jsdom does not apply stylesheets, so the CSS text is read from disk. Tests run with cwd web/.
const appCss: string = readFileSync('src/styles/app.css', 'utf8');
const tokensCss: string = readFileSync('src/styles/tokens.css', 'utf8');

const stripComments = (s: string): string => s.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '));

function block(css: string, opener: string): string {
  const src = stripComments(css);
  const start = src.indexOf(opener);
  if (start < 0) return '';
  const end = src.indexOf('}', start);
  return src.slice(start + opener.length, end);
}
const light = block(tokensCss, ':root {');
const dark = block(tokensCss, ':root[data-theme="dark"] {');

function decl(b: string, name: string): string | undefined {
  const m = new RegExp('(?:^|[;\\s{])' + name.replace(/-/g, '\\-') + '\\s*:\\s*([^;]+);').exec(b);
  return m ? m[1].trim() : undefined;
}

describe('MF-38/T3 tokens', () => {
  it('light and dark blocks both declare --fs-scale: 1.15 (unitless)', () => {
    expect(decl(light, '--fs-scale')).toBe('1.15');
    expect(decl(dark, '--fs-scale')).toBe('1.15');
  });

  it('light and dark blocks both declare --donut-gap: 4 (unitless degrees)', () => {
    expect(decl(light, '--donut-gap')).toBe('4');
    expect(decl(dark, '--donut-gap')).toBe('4');
  });

  it('light and dark blocks both declare --fs-title: 30px and --r-sm: 6px', () => {
    expect(decl(light, '--fs-title')).toBe('30px');
    expect(decl(dark, '--fs-title')).toBe('30px');
    expect(decl(light, '--r-sm')).toBe('6px');
    expect(decl(dark, '--r-sm')).toBe('6px');
  });

  it('--accent-tint is #f7e8da in light and #43301f in dark', () => {
    expect(decl(light, '--accent-tint')?.toLowerCase()).toBe('#f7e8da');
    expect(decl(dark, '--accent-tint')?.toLowerCase()).toBe('#43301f');
  });

  it('dark --bg-review keeps the light hue (within 25 deg), has saturation >= 15%, and is not the rejected butter', () => {
    const resolve = (b: string, name: string, depth = 0): string | undefined => {
      let v = decl(b, name) ?? (b === dark ? decl(light, name) : undefined);
      for (let i = 0; v && i < 5; i++) {
        const m = /^var\((--[\w-]+)\)$/.exec(v);
        if (!m) break;
        v = decl(b, m[1]) ?? decl(light, m[1]);
      }
      return depth > 0 ? undefined : v;
    };
    const toHsl = (c: string | undefined): [number, number, number] => {
      expect(c, 'colour must resolve to hex or rgb').toBeDefined();
      let r: number, g: number, b: number;
      const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(c as string);
      const rgb = /^rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/i.exec(c as string);
      if (hex) {
        const h = hex[1].length === 3 ? hex[1].replace(/./g, (x) => x + x) : hex[1];
        [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
      } else if (rgb) {
        [r, g, b] = [Number(rgb[1]), Number(rgb[2]), Number(rgb[3])];
      } else {
        throw new Error('unparseable colour: ' + c);
      }
      r /= 255; g /= 255; b /= 255;
      const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
      if (d === 0) return [0, 0, l * 100];
      const s = d / (1 - Math.abs(2 * l - 1));
      let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
      h = (h * 60 + 360) % 360;
      return [h, s * 100, l * 100];
    };
    const lightC = resolve(light, '--bg-review');
    const darkC = resolve(dark, '--bg-review');
    const [hl] = toHsl(lightC);
    const [hd, sd] = toHsl(darkC);
    const diff = Math.abs(hd - hl);
    const dist = Math.min(diff, 360 - diff);
    expect(['#332c18', '#241f1c']).not.toContain((darkC ?? '').toLowerCase());
    expect(dist, 'hue distance dark vs light (' + darkC + ' vs ' + lightC + ')').toBeLessThanOrEqual(25);
    expect(sd, 'dark saturation % (' + darkC + ')').toBeGreaterThanOrEqual(15);
  });
});

describe('MF-38/T3 app.css type scale', () => {
  const lightVars = new Map<string, string>();
  for (const m of light.matchAll(/(--fs-[\w-]+)\s*:\s*([^;]+);/g)) lightVars.set(m[1], m[2].trim());

  const src = stripComments(appCss);
  type D = { line: number; value: string };
  const decls: D[] = [];
  for (const m of src.matchAll(/font-size\s*:\s*([^;}]+)[;}]/g)) {
    decls.push({ line: src.slice(0, m.index).split('\n').length, value: m[1].trim() });
  }

  const px = (s: string): number | undefined => {
    const t = s.trim();
    const m = /^(\d+(?:\.\d+)?)px$/.exec(t);
    if (m) return Number(m[1]);
    const v = /^var\((--fs-[\w-]+)\)$/.exec(t);
    if (v) {
      const r = lightVars.get(v[1]);
      return r ? px(r) : undefined;
    }
    return undefined;
  };
  const wrapped = (v: string): string | undefined => /^calc\(\s*(.+?)\s*\*\s*var\(--fs-scale\)\s*\)$/.exec(v)?.[1];

  it('every font-size below 18px is calc(<same size> * var(--fs-scale)); 18px+ and min()/clamp() are exempt and unscaled', () => {
    const offenders: string[] = [];
    for (const d of decls) {
      if (/^(min|clamp)\(/.test(d.value)) {
        if (d.value.includes('--fs-scale')) offenders.push('L' + d.line + ' ' + d.value);
        continue;
      }
      const inner = wrapped(d.value);
      const size = px(inner ?? d.value);
      if (size === undefined) continue;
      if (size < 18) {
        if (inner === undefined) offenders.push('L' + d.line + ' ' + d.value);
      } else if (d.value.includes('--fs-scale')) {
        offenders.push('L' + d.line + ' ' + d.value);
      }
    }
    expect(decls.length, 'font-size declarations parsed').toBeGreaterThanOrEqual(90);
    expect(offenders, offenders.length + ' offenders, first 10: ' + offenders.slice(0, 10).join(' | ')).toEqual([]);
  });

  it('no font-size of 18px or more is wrapped in calc(... * var(--fs-scale))', () => {
    const bad = decls
      .filter((d) => {
        const inner = wrapped(d.value);
        const size = inner === undefined ? undefined : px(inner);
        return size !== undefined && size >= 18;
      })
      .map((d) => 'L' + d.line + ' ' + d.value);
    expect(decls.length, 'font-size declarations parsed').toBeGreaterThanOrEqual(90);
    expect(bad, bad.slice(0, 10).join(' | ')).toEqual([]);
  });
});
