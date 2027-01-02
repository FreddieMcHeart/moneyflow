// Made-up bank loads for the MF-54 page tests.
import type { BankLoad } from '../api';

/** A state with no card: a test about something else answers /api/bank-load with it. */
export const NO_BANK: BankLoad = {
  can_load: false, state: 'never', run: null, by: null, started_at: null, ended_at: null, last_ok_at: null,
  progress: null, result: null, error: null, held: [], answers_changed: [],
};

export const noBank = (): Response =>
  new Response(JSON.stringify(NO_BANK), { status: 200, headers: { 'content-type': 'application/json' } });

/** An ISO time built from the local clock of the machine, so the words on the page don't depend on its zone. */
export const at = (day: number, hour: number, minute: number, second = 0, year = 2030, month = 1): string =>
  new Date(year, month - 1, day, hour, minute, second).toISOString();

export const doneLoad = (ended: string, over: Partial<BankLoad> = {}): BankLoad => ({
  ...NO_BANK, can_load: true, state: 'done', run: 'r-1', by: 'schedule', started_at: ended, ended_at: ended,
  last_ok_at: ended, result: { added: 6, changed: 0, balances_ok: true, differences: 0 }, ...over,
});

export const goingLoad = (progress: Partial<NonNullable<BankLoad['progress']>> = {}, over: Partial<BankLoad> = {}): BankLoad => ({
  ...NO_BANK, can_load: true, state: 'going', run: 'r-2', by: 'schedule', started_at: at(10, 7, 0),
  progress: { step: 2, steps: 6, share: 0.44, doing: 'statement', grew: false, minutes_left: 2, ...progress }, ...over,
});

export const failedLoad = (code: string, over: Partial<BankLoad> = {}): BankLoad => ({
  ...NO_BANK, can_load: true, state: 'failed', run: 'r-3', by: 'button', started_at: at(10, 7, 0),
  ended_at: at(10, 7, 4), last_ok_at: at(10, 7, 3), error: { code }, ...over,
});
