import { vi } from 'vitest';

type Spy = { mock: { calls: unknown[][]; invocationCallOrder: number[] } };

/** A call with no filter, so every cached query goes stale, made after the last write was sent. */
export function allStale(invalidate: Spy): boolean {
  const { calls, invocationCallOrder } = vi.mocked(globalThis.fetch).mock;
  const written = Math.max(0, ...calls.map(([, init], i) => ((init?.method ?? 'GET') === 'GET' ? 0 : invocationCallOrder[i]!)));
  return written > 0 && invalidate.mock.calls.some((c, i) => c.length === 0 && invalidate.mock.invocationCallOrder[i]! > written);
}
