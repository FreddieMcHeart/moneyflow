import '@testing-library/jest-dom/vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Meta } from '../api';
import {
  ANSWERED, effectOf, flat, isOn, json, salaryOf, startOption, stubMedia, stubSalaryApi, waiting, type Stub,
} from '../test/salary';
import { listOptions, pickOption } from '../test/select';
import { SalaryMonthForm } from './SalaryMonth';
import { ThisCycleScreen } from './ThisCycle';

// MF-52/T3, behaviour 1-3 and 5-8. Made-up data only.

beforeEach(() => {
  localStorage.clear();
  stubMedia(false);
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

const OWN = '29 Jan, the day it came';
const KEYS = ['meta', 'transactions', 'cycle', 'months', 'plan', 'accounts', 'salary', 'transaction-history'];

function mount(ui: React.ReactElement, path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
  const stale = () => invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] } | undefined)?.queryKey?.[0]);
  return { view, stale, forget: () => invalidate.mockClear() };
}

function mountForm(opts: Stub = {}, canRemove = false) {
  const api = stubSalaryApi(opts);
  const onSaved = vi.fn();
  const onClose = vi.fn();
  const m = mount(<SalaryMonthForm id="s1" canRemove={canRemove} onClose={onClose} onSaved={onSaved} />);
  return { ...m, ...api, onSaved, onClose, root: m.view.baseElement as HTMLElement };
}

const save = () => screen.getByRole('button', { name: 'Save' });
const monthBox = () => screen.findByLabelText('Month');
const ready = () => waitFor(() => expect(save()).toBeEnabled());

describe('the form', () => {
  it('shows the question and the salary', async () => {
    const { root } = mountForm();
    expect(await screen.findByText('Which month is this salary for?')).toBeInTheDocument();
    await waitFor(() => expect(flat(root)).toMatch(/Sample salary · \$1\s?000\.00 · came 29 Jan/));
  });

  it('offers the months by name and opens on the suggested one', async () => {
    mountForm();
    const box = await monthBox();
    expect(box).toHaveTextContent('February 2099');
    expect(await listOptions(userEvent, box)).toEqual(['December 2098', 'January 2099', 'February 2099']);
  });

  it('asks for the suggested month with no start', async () => {
    const { previews } = mountForm();
    await waitFor(() => expect(previews().length).toBeGreaterThan(0));
    expect(previews()[0].get('month')).toBe('2099-02');
    expect(previews()[0].has('start')).toBe(false);
  });

  it('a new month asks with no start, and the start of the answer is the one that is on', async () => {
    const { previews, root } = mountForm();
    const box = await monthBox();
    await ready();
    await pickOption(userEvent, box, 'January 2099');
    await waitFor(() => expect(previews().at(-1)?.get('month')).toBe('2099-01'));
    expect(previews().at(-1)?.has('start')).toBe(false);
    await waitFor(() => expect(isOn(startOption(root, '1 Jan'))).toBe(true));
    expect(isOn(startOption(root, OWN))).toBe(false);
  });

  it('the starts are the day it came and the 1st of the chosen month', async () => {
    const { root } = mountForm();
    await ready();
    expect(isOn(startOption(root, OWN))).toBe(true);
    expect(isOn(startOption(root, '1 Feb'))).toBe(false);
    expect(screen.getByText('Counts from')).toBeInTheDocument();
  });

  it('a stored day that is neither is a third start in its month', async () => {
    const { root } = mountForm({
      salary: salaryOf({ month: '2099-02', start: '2099-02-03' }),
      preview: (q) => json(effectOf(q.get('month') as string, q.get('start') ?? '2099-02-03')),
    });
    await screen.findByText('February starts on 3 Feb');
    expect(isOn(startOption(root, '3 Feb'))).toBe(true);
    startOption(root, OWN);
    startOption(root, '1 Feb');
  });

  it('a stored day is not a start of another month', async () => {
    const { root } = mountForm({ salary: salaryOf({ month: '2099-02', start: '2099-02-03' }) });
    const box = await monthBox();
    await waitFor(() => startOption(root, '3 Feb'));
    await pickOption(userEvent, box, 'January 2099');
    await waitFor(() => startOption(root, '1 Jan'));
    expect(() => startOption(root, '3 Feb')).toThrow('0 start options');
  });

  it('equal days show once', async () => {
    const { root } = mountForm({
      salary: salaryOf({ date: '2099-02-01' }),
      preview: (q) => json(effectOf(q.get('month') as string, q.get('start') ?? '2099-02-01')),
    });
    await ready();
    expect(within(root).queryAllByText(/^1 Feb/)).toHaveLength(1);
  });

  it('a click on a start asks for a preview with it and turns it on', async () => {
    const { previews, root } = mountForm();
    await ready();
    await userEvent.click(startOption(root, '1 Feb'));
    await waitFor(() => expect(previews().at(-1)?.get('start')).toBe('2099-02-01'));
    expect(previews().at(-1)?.get('month')).toBe('2099-02');
    await screen.findByText('February starts on 1 Feb');
    expect(isOn(startOption(root, '1 Feb'))).toBe(true);
  });

  it('shows the effect lines of the preview', async () => {
    mountForm();
    expect(await screen.findByText('February starts on 29 Jan')).toBeInTheDocument();
    expect(screen.getByText('January ends on 28 Jan')).toBeInTheDocument();
    expect(screen.getByText('6 transactions move from January to February')).toBeInTheDocument();
  });

  it('counts while a preview is read, with Save off', async () => {
    mountForm({ preview: () => new Promise<Response>(() => undefined) });
    expect(await screen.findByText('Counting what changes…')).toBeInTheDocument();
    expect(save()).toBeDisabled();
  });

  it('a refused preview shows the reason as an alert, with Save off', async () => {
    mountForm({ preview: () => json({ detail: "February can't start on 29 Jan" }, 409) });
    expect(await screen.findByRole('alert')).toHaveTextContent("February can't start on 29 Jan");
    expect(save()).toBeDisabled();
  });

  it('a late answer for an older month is ignored', async () => {
    let late: (r: Response) => void = () => undefined;
    mountForm({
      preview: (q) => (q.get('month') === '2099-01' ? new Promise<Response>((r) => { late = r; }) : undefined),
    });
    const box = await monthBox();
    await ready();
    await pickOption(userEvent, box, 'January 2099');
    await screen.findByText('Counting what changes…');
    await pickOption(userEvent, box, 'December 2098');
    await screen.findByText('December starts on 1 Dec');
    await act(async () => late(json(effectOf('2099-01', '2099-01-01'))));
    expect(screen.getByText('December starts on 1 Dec')).toBeInTheDocument();
    expect(screen.queryByText('January starts on 1 Jan')).toBeNull();
  });

  it('Save is off when the answer is the stored one', async () => {
    mountForm({ salary: ANSWERED });
    await screen.findByText('February starts on 29 Jan');
    expect(save()).toBeDisabled();
  });

  it('Save is on for the stored month with another start', async () => {
    const { root } = mountForm({ salary: ANSWERED });
    await screen.findByText('February starts on 29 Jan');
    await userEvent.click(startOption(root, '1 Feb'));
    await ready();
  });

  it('Save is on for the stored start day in another month', async () => {
    const { root } = mountForm({ salary: ANSWERED });
    const box = await monthBox();
    await pickOption(userEvent, box, 'January 2099');
    await waitFor(() => startOption(root, '1 Jan'));
    await userEvent.click(startOption(root, OWN));
    await ready();
  });

  it('Cancel closes and writes nothing', async () => {
    const { onClose, writes } = mountForm();
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel' }));
    expect(onClose).toHaveBeenCalled();
    expect(writes()).toEqual([]);
  });
});

describe('save and remove', () => {
  it('Save sends the month and the start that are on, and hands back no previous answer', async () => {
    const { writes, onSaved } = mountForm();
    await ready();
    await userEvent.click(save());
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(writes()).toEqual([{ url: '/api/salaries/s1/month', method: 'PUT', body: { month: '2099-02', start: '2099-01-29' } }]);
    expect(onSaved).toHaveBeenCalledWith({ id: 's1', message: 'February, from 29 Jan', previous: null });
  });

  it('a change hands back the answer that was there before', async () => {
    const { onSaved, root } = mountForm({ salary: ANSWERED });
    await screen.findByText('February starts on 29 Jan');
    await userEvent.click(startOption(root, '1 Feb'));
    await ready();
    await userEvent.click(save());
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith({
      id: 's1', message: 'February, from 1 Feb', previous: { month: '2099-02', start: '2099-01-29' },
    }));
  });

  it('a save makes every list that shows months stale', async () => {
    const { stale, onSaved } = mountForm();
    await ready();
    await userEvent.click(save());
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    await waitFor(() => expect(stale()).toEqual(expect.arrayContaining(KEYS)));
  });

  it('there is no "Remove month" without canRemove', async () => {
    mountForm({ salary: ANSWERED });
    await screen.findByText('February starts on 29 Jan');
    expect(screen.queryByRole('button', { name: 'Remove month' })).toBeNull();
  });

  it('"Remove month" shows what the removal does, with Cancel and Remove, and writes nothing', async () => {
    const { previews, writes } = mountForm({ salary: ANSWERED }, true);
    await userEvent.click(await screen.findByRole('button', { name: 'Remove month' }));
    expect(await screen.findByText('Remove the month of this salary?')).toBeInTheDocument();
    expect(await screen.findByText('The salary waits for a month again')).toBeInTheDocument();
    expect(screen.getByText('February goes away, January goes on')).toBeInTheDocument();
    expect(screen.getByText('6 transactions move back to January')).toBeInTheDocument();
    expect(previews().at(-1)?.get('remove')).toBe('true');
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remove' })).toBeInTheDocument();
    expect(writes()).toEqual([]);
  });

  it('Remove deletes the month, hands back the answer before and makes the lists stale', async () => {
    const { writes, onSaved, stale } = mountForm({ salary: ANSWERED }, true);
    await userEvent.click(await screen.findByRole('button', { name: 'Remove month' }));
    const remove = await screen.findByRole('button', { name: 'Remove' });
    await waitFor(() => expect(remove).toBeEnabled());
    await userEvent.click(remove);
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith({
      id: 's1', message: 'The salary waits for a month again', previous: { month: '2099-02', start: '2099-01-29' },
    }));
    expect(writes()).toEqual([{ url: '/api/salaries/s1/month', method: 'DELETE', body: undefined }]);
    await waitFor(() => expect(stale()).toEqual(expect.arrayContaining(KEYS)));
  });
});

describe('refused writes and Cancel', () => {
  it('a refused save keeps the dialog with the reason, makes nothing stale and turns Save on again', async () => {
    const api = mountCycle({ put: () => json({ detail: "February can't start on 29 Jan" }, 409) });
    await userEvent.click((await cards())[0]);
    await ready();
    api.forget();
    await userEvent.click(save());
    const dialog = screen.getByRole('dialog');
    expect(await within(dialog).findByRole('alert')).toHaveTextContent("February can't start on 29 Jan");
    await ready();
    expect(api.writes()).toHaveLength(1);
    expect(api.stale()).toEqual([]);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('Cancel in the removal view goes back to the form and writes nothing', async () => {
    const { writes, onClose } = mountForm({ salary: ANSWERED }, true);
    await userEvent.click(await screen.findByRole('button', { name: 'Remove month' }));
    await screen.findByText('Remove the month of this salary?');
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(await screen.findByLabelText('Month')).toHaveTextContent('February 2099');
    expect(screen.getByRole('button', { name: 'Remove month' })).toBeInTheDocument();
    expect(screen.queryByText('Remove the month of this salary?')).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
    expect(writes()).toEqual([]);
  });
});

const TWO = [waiting('s1'), waiting('s2', { description: 'Sample bonus', date: '2099-02-10', amount: '200.00' })];
const cards = () => screen.findAllByRole('button', { name: 'Choose month' });
const meta = (list = TWO.slice(0, 1)): Partial<Meta> => ({ waiting_salaries: list });

function mountCycle(opts: Stub = {}, path = '/') {
  const api = stubSalaryApi({ meta: meta(), ...opts });
  const m = mount(<ThisCycleScreen />, path);
  return { ...m, ...api, root: m.view.baseElement as HTMLElement };
}

async function answerCard(): Promise<void> {
  await userEvent.click((await cards())[0]);
  await ready();
  await userEvent.click(save());
}

const before = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

describe('the cards on This cycle', () => {
  it('a waiting salary has a card with its amount and day', async () => {
    const { root } = mountCycle();
    expect(await cards()).toHaveLength(1);
    expect(screen.getByText('Which month is this salary for?')).toBeInTheDocument();
    expect(flat(root)).toMatch(/Sample salary · \$1\s?000\.00 · 29 Jan/);
    expect(flat(root)).toContain('It is not in any month yet');
  });

  it.each([['computer', false], ['phone', true]])('on the %s the card is under the headline, above the numbers', async (_name, phone) => {
    stubMedia(phone);
    const { root } = mountCycle();
    const button = (await cards())[0];
    const headline = await screen.findByRole('heading', { level: 1 });
    expect(before(headline, button)).toBe(true);
    expect(before(button, within(root).getAllByText(/income/i)[0])).toBe(true);
    expect(root.querySelector('.cycle')?.getAttribute('data-layout')).toBe(phone ? 'mobile' : 'desktop');
  });

  it('two waiting salaries: one card each, oldest first, and each opens its own', async () => {
    const { calls, root } = mountCycle({ meta: meta(TWO) });
    const buttons = await cards();
    expect(buttons).toHaveLength(2);
    expect(flat(root)).toMatch(/Sample salary ·.*Sample bonus ·/);
    await userEvent.click(buttons[1]);
    await waitFor(() => expect(calls.some((c) => c.url === '/api/salaries/s2')).toBe(true));
    expect(calls.some((c) => c.url === '/api/salaries/s1')).toBe(false);
  });

  it('the card shows for a month named in the address', async () => {
    mountCycle({}, '/?month=2098-12');
    expect(await cards()).toHaveLength(1);
  });

  it('with no open cycle the card is above the page', async () => {
    mountCycle({ cycle: () => json({ detail: 'no open cycle' }, 404) });
    const button = (await cards())[0];
    expect(before(button, await screen.findByText('Nothing here yet'))).toBe(true);
  });

  it('the button opens the form in a dialog with no "Remove month"', async () => {
    mountCycle();
    await userEvent.click((await cards())[0]);
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByLabelText('Month')).toHaveTextContent('February 2099');
    expect(within(dialog).queryByRole('button', { name: 'Remove month' })).toBeNull();
  });

  it('after a save the dialog closes, the card goes and the toast says the month and the day', async () => {
    mountCycle();
    await answerCard();
    const toast = await screen.findByRole('status');
    expect(toast).toHaveTextContent('February, from 29 Jan');
    expect(within(toast).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Choose month' })).toBeNull());
  });

  it('Undo of a first answer removes it and makes the lists stale', async () => {
    const { writes, stale, forget } = mountCycle();
    await answerCard();
    const toast = await screen.findByRole('status');
    await waitFor(() => expect(stale()).toEqual(expect.arrayContaining(KEYS)));
    forget();
    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(writes().map((c) => c.method)).toEqual(['PUT', 'DELETE']));
    expect(writes()[1].url).toBe('/api/salaries/s1/month');
    await waitFor(() => expect(stale()).toEqual(expect.arrayContaining(KEYS)));
  });

  it('a refused Undo shows the reason in the toast', async () => {
    const api = mountCycle({ salary: ANSWERED, put: (n) => (n === 0 ? undefined : json({ detail: "this month can't be chosen" }, 400)) });
    await userEvent.click((await cards())[0]);
    await screen.findByText('February starts on 29 Jan');
    await userEvent.click(startOption(topDialogRoot(), '1 Feb'));
    await ready();
    await userEvent.click(save());
    const toast = await screen.findByRole('status');
    await userEvent.click(within(toast).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent("Undo failed: this month can't be chosen"));
    expect(api.writes()).toHaveLength(2);
  });

  it('an Undo refused by a copy shows only the text of the API', async () => {
    mountCycle({ salary: ANSWERED, put: (n) => (n === 0 ? undefined : json({ detail: 'This is a copy, changes are off' }, 409)) });
    await userEvent.click((await cards())[0]);
    await screen.findByText('February starts on 29 Jan');
    await userEvent.click(startOption(topDialogRoot(), '1 Feb'));
    await ready();
    await userEvent.click(save());
    await userEvent.click(within(await screen.findByRole('status')).getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent(/^This is a copy, changes are off/));
  });
});

function topDialogRoot(): HTMLElement {
  return screen.getAllByRole('dialog').at(-1) as HTMLElement;
}
