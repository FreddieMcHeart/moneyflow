import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  ApiError, getMeta, getSalary, previewSalaryMonth, previewSalaryRemoval, putSalaryMonth, removeSalaryMonth,
} from './api';

// MF-52/T3: the five salary calls. Made-up data only.

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const ANSWER = { said: 'by the server' };

function stub() {
  const fn = vi.fn<typeof fetch>(() =>
    Promise.resolve(new Response(JSON.stringify(ANSWER), { status: 200, headers: { 'content-type': 'application/json' } })));
  vi.stubGlobal('fetch', fn);
  return () => fn.mock.calls.map(([url, init]) => ({
    url: String(url), method: init?.method ?? 'GET', body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
  }));
}

const CASES: [string, () => Promise<unknown>, string, string, unknown][] = [
  ['getSalary', () => getSalary('a/1'), 'GET', '/api/salaries/a%2F1', undefined],
  ['previewSalaryMonth with no start', () => previewSalaryMonth('a/1', '2099-02'), 'GET', '/api/salaries/a%2F1/preview?month=2099-02', undefined],
  ['previewSalaryMonth with a start', () => previewSalaryMonth('a/1', '2099-02', '2099-01-29'), 'GET', '/api/salaries/a%2F1/preview?month=2099-02&start=2099-01-29', undefined],
  ['previewSalaryRemoval', () => previewSalaryRemoval('a/1'), 'GET', '/api/salaries/a%2F1/preview?remove=true', undefined],
  ['putSalaryMonth', () => putSalaryMonth('a/1', { month: '2099-02', start: '2099-01-29' }), 'PUT', '/api/salaries/a%2F1/month', { month: '2099-02', start: '2099-01-29' }],
  ['removeSalaryMonth', () => removeSalaryMonth('a/1'), 'DELETE', '/api/salaries/a%2F1/month', undefined],
];

describe('the salary calls', () => {
  it.each(CASES)('%s', async (_name, call, method, url, body) => {
    const sent = stub();
    expect(await call()).toEqual(ANSWER);
    expect(sent()).toEqual([{ url, method, body }]);
  });

  it.each(CASES)('mock mode: %s answers 404 with no request', async (_name, call) => {
    vi.stubEnv('VITE_MOCK', '1');
    const sent = stub();
    const failed = await call().then(() => null, (e: unknown) => e);
    expect(failed).toBeInstanceOf(ApiError);
    expect((failed as ApiError).status).toBe(404);
    expect(sent()).toEqual([]);
  });

  it('mock mode: no salary waits', async () => {
    vi.stubEnv('VITE_MOCK', '1');
    expect((await getMeta()).waiting_salaries).toEqual([]);
  });
});
