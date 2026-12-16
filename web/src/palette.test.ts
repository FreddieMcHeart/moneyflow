import { describe, expect, it } from 'vitest';
import fixture from './palette.fixture.json';
import { PRESETS, catVars, derive } from './palette';

const exp = fixture.derived as Record<string, { lStrong: string; lOver: string; lTint: string; dBase: string; dStrong: string; dTint: string }>;

describe('PRESETS (MF-32/T1)', () => {
  it('equals fixture.presets: 20 colours in board order', () => {
    expect(PRESETS).toHaveLength(20);
    expect([...PRESETS]).toEqual(fixture.presets);
  });
});

describe('derive (MF-32/T1)', () => {
  it('has 22 fixture inputs', () => {
    expect(Object.keys(exp)).toHaveLength(22);
  });

  it.each(Object.keys(exp))('derive(%s) equals the fixture, exact hex', (hex) => {
    expect(derive(hex)).toEqual(exp[hex]);
  });

  it('AC3: Other #c9c6cc gives tint #f2eff5, ink #5f5c62, dTint #2b292e, dStrong #e9e6ed', () => {
    const d = derive('#c9c6cc');
    expect(d.lTint).toBe('#f2eff5');
    expect(d.lStrong).toBe('#5f5c62');
    expect(d.dTint).toBe('#2b292e');
    expect(d.dStrong).toBe('#e9e6ed');
  });

  it('accepts upper case', () => {
    expect(derive('#F7C3AA')).toEqual(exp['#f7c3aa']);
  });

  it('returns the same object for the same hex twice (memo)', () => {
    expect(derive('#f7c3aa')).toBe(derive('#f7c3aa'));
    expect(derive('#F7C3AA')).toBe(derive('#f7c3aa'));
  });
});

describe('catVars (MF-32/T1)', () => {
  it('#f7c3aa gives exactly the 8 keys with values mapped from the fixture', () => {
    const e = exp['#f7c3aa'];
    expect(catVars('#f7c3aa')).toEqual({
      '--cat-l': '#f7c3aa',
      '--cat-d': e.dBase,
      '--cat-over-l': e.lOver,
      '--cat-over-d': e.dStrong,
      '--cat-tint-l': e.lTint,
      '--cat-tint-d': e.dTint,
      '--cat-ink-l': e.lStrong,
      '--cat-ink-d': e.dStrong,
    });
  });

  it('undefined gives exactly the two --cat-none vars', () => {
    expect(catVars(undefined)).toEqual({ '--cat-l': 'var(--cat-none)', '--cat-d': 'var(--cat-none)' });
  });
});
