import { afterEach, describe, expect, it, vi } from 'vitest';
import { leaveHeldOut, settleAsSpending } from './api';
import { NO_BANK } from './test/bankLoad';
import { json } from './test/salary';

// MF-54/T8 (red). The two requests of a held row.

const ID = 't/1 ?#';
const PATH = '/api/bank-load/held/t%2F1%20%3F%23';
const ANSWER = { ...NO_BANK, state: 'done' as const, run: 'r-7' };

let calls: { url: string; method: string; body: unknown; headers: Record<string, string> }[];

function answer(res: () => Response) {
  calls = [];
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({
      url: String(input),
      method: init?.method ?? 'GET',
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init?.headers ?? {}) as Record<string, string>,
    });
    return Promise.resolve(res());
  }));
}
afterEach(() => vi.unstubAllGlobals());

describe('settleAsSpending and leaveHeldOut', () => {
  it.each([['Groceries'], [null]])('spending with subcategory %s: a POST with the id encoded, the answer comes back', async (subcategory) => {
    answer(() => json(ANSWER));
    const got = await settleAsSpending(ID, { category: 'Food', subcategory });
    expect(calls.map((c) => [c.method, c.url, c.body])).toEqual([['POST', PATH + '/spending', { category: 'Food', subcategory }]]);
    expect(calls[0]?.headers['x-requested-with']).toBe('XMLHttpRequest');
    expect(calls[0]?.headers['content-type']).toBe('application/json');
    expect(got).toEqual(ANSWER);
  });

  it('not counted: a POST with the note, the answer comes back', async () => {
    answer(() => json(ANSWER));
    const got = await leaveHeldOut(ID, 'paid in cash');
    expect(calls.map((c) => [c.method, c.url, c.body])).toEqual([['POST', PATH + '/not-counted', { note: 'paid in cash' }]]);
    expect(got).toEqual(ANSWER);
  });

  it.each([
    ['spending', () => settleAsSpending(ID, { category: 'Food', subcategory: null })],
    ['not counted', () => leaveHeldOut(ID, 'x')],
  ])('%s refused: an ApiError with the detail of the server', async (_name, send) => {
    answer(() => json({ detail: 'not held' }, 404));
    await expect(send()).rejects.toMatchObject({ name: 'ApiError', status: 404, detail: 'not held' });
    expect(calls.map((c) => c.method)).toEqual(['POST']);
  });
});
