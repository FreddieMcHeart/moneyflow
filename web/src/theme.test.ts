import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { initialTheme, useTheme } from './theme';

const KEY = 'moneyflow-theme';

describe('initialTheme', () => {
  // A test expecting only 'light' would pass against the stub, so each light case is paired with a dark one.
  it('a stored value wins over the system preference, both ways', () => {
    expect(initialTheme('dark', false)).toBe('dark');
    expect(initialTheme('light', true)).toBe('light');
  });
  it('nothing stored follows the system preference', () => {
    expect(initialTheme(null, true)).toBe('dark');
    expect(initialTheme(null, false)).toBe('light');
  });
  it('an unknown stored value falls back to light when the system is light', () => {
    expect(initialTheme('sepia', false)).toBe('light');
    expect(initialTheme(null, true)).toBe('dark');
  });
});

describe('useTheme', () => {
  beforeEach(() => {
    localStorage.clear();
    delete document.documentElement.dataset.theme;
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    delete document.documentElement.dataset.theme;
  });

  it('the setter updates html data-theme and the storage key', () => {
    const { result } = renderHook(() => useTheme());
    act(() => result.current[1]('dark'));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(localStorage.getItem(KEY)).toBe('dark');
    expect(result.current[0]).toBe('dark');
  });

  it('the setter still updates html data-theme when localStorage throws', () => {
    const boom = () => {
      throw new Error('storage blocked');
    };
    vi.stubGlobal('localStorage', { getItem: boom, setItem: boom, removeItem: boom, clear: boom });
    const { result } = renderHook(() => useTheme());
    expect(() => act(() => result.current[1]('dark'))).not.toThrow();
    expect(document.documentElement.dataset.theme).toBe('dark');
  });
});
