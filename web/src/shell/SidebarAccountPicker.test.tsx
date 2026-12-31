import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useRef, useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AccountRow } from '../api';
import { AnchoredPopover } from '../components/AnchoredPopover';
import type { AccountChoice, BigNumber } from '../sidebarAccounts';
import { SidebarAccountPicker } from './SidebarAccountPicker';

const row = (id: string, name: string, kind: AccountRow['kind']): AccountRow => ({
  id,
  name,
  kind,
  owner: 'Alex',
  currency: 'UAH',
  balance: '12500.00',
  balance_uah: '12500.00',
  available: null,
  read_at: null,
  stale: false,
});

// the API's order here is not the panel's order
const BELLA = row('p-bella', 'Bella', 'debt');
const CASH = row('cash-1', 'Cash in hand', 'cash');
const MAIN = row('b-main', 'Main card', 'bank');
const BOND = row('i-1', 'Savings bond', 'investment');
const EVERYDAY = row('b-every', 'Everyday card', 'bank');
const ALL = [BELLA, CASH, MAIN, BOND, EVERYDAY];

type HarnessProps = {
  accounts: AccountRow[];
  onChange: (id: string, shown: boolean) => void;
  initial?: BigNumber;
  onNumber?: (n: BigNumber) => void;
};

function Harness({ accounts, onChange, initial = 'total', onNumber }: HarnessProps) {
  const [number, setNumber] = useState<BigNumber>(initial);
  const card = useRef<HTMLDivElement>(null);
  const [choice, setChoice] = useState<AccountChoice>({ 'b-every': false });
  return (
    <>
      <div ref={card}>
        <a href="#accounts">Card link</a>
        <SidebarAccountPicker
          accounts={accounts}
          choice={choice}
          anchor={card}
          number={number}
          onNumber={(n) => {
            onNumber?.(n);
            setNumber(n);
          }}
          onChange={(id, shown) => {
            onChange(id, shown);
            setChoice((c) => ({ ...c, [id]: shown }));
          }}
        />
      </div>
      <button type="button">Outside</button>
    </>
  );
}

const NAME = 'Choose accounts for the sidebar';

function mount(accounts: AccountRow[] = ALL, more: Pick<HarnessProps, 'initial' | 'onNumber'> = {}) {
  const onChange = vi.fn();
  render(<Harness accounts={accounts} onChange={onChange} {...more} />);
  return onChange;
}

function chooseButton(): HTMLElement {
  const b = screen.queryByRole('button', { name: NAME });
  expect(b, 'the "Choose" button').not.toBeNull();
  return b as HTMLElement;
}

async function open(accounts: AccountRow[] = ALL, more: Pick<HarnessProps, 'initial' | 'onNumber'> = {}) {
  const onChange = mount(accounts, more);
  const button = chooseButton();
  await userEvent.click(button);
  const dialog = screen.queryByRole('dialog', { name: 'Shown in the sidebar' });
  expect(dialog, 'the panel').not.toBeNull();
  const panel = dialog as HTMLElement;
  return { onChange, button, panel, boxes: within(panel).getAllByRole('checkbox') };
}

function bigSelect(panel: HTMLElement): HTMLElement {
  const s = within(panel).queryByRole('combobox', { name: 'Big number' });
  expect(s, 'the "Big number" select').not.toBeNull();
  return s as HTMLElement;
}

const closed = () => expect(screen.queryByRole('dialog'), 'the panel').toBeNull();

describe('SidebarAccountPicker: the button', () => {
  it('is a .btn "Choose" with the accessible name, haspopup dialog and aria-expanded false', () => {
    mount();
    const b = chooseButton();
    expect(b).toHaveClass('btn', 'side-bal-choose');
    expect(b).toHaveTextContent(/^Choose$/);
    expect(b).toHaveAttribute('aria-haspopup', 'dialog');
    expect(b).toHaveAttribute('aria-expanded', 'false');
    closed();
  });

  it('opens the panel and says aria-expanded true', async () => {
    const { button } = await open();
    expect(button).toHaveAttribute('aria-expanded', 'true');
  });
});

describe('SidebarAccountPicker: the panel', () => {
  it('shows the title as text and the total line last', async () => {
    const { panel } = await open();
    const title = within(panel).getByText('Shown in the sidebar');
    const note = within(panel).getByText("Ticks don't change the big number");
    expect(title).toBeVisible();
    expect(panel.textContent?.startsWith('Shown in the sidebar')).toBe(true);
    expect(panel.textContent?.endsWith(note.textContent as string)).toBe(true);
  });

  it('has a named group per kind, bank, cash, investment, debt, whatever the order of the API', async () => {
    const { panel } = await open();
    const groups = within(panel).getAllByRole('group');
    const titles = ['Bank accounts', 'Cash', 'Investments', 'People who owe me'];
    expect(groups).toHaveLength(4);
    groups.forEach((g, i) => expect(g).toHaveAccessibleName(titles[i]));
  });

  it("keeps the API's order inside a group, one label.side-pick-row per account", async () => {
    const { panel, boxes } = await open();
    const bank = within(panel).getByRole('group', { name: 'Bank accounts' });
    const inBank = within(bank).getAllByRole('checkbox');
    expect(inBank).toHaveLength(2);
    expect(inBank[0]).toHaveAccessibleName('Main card');
    expect(inBank[1]).toHaveAccessibleName('Everyday card');
    const rows = boxes.map((b) => b.closest('label.side-pick-row'));
    expect(rows.every((r) => r !== null)).toBe(true);
    expect(new Set(rows).size).toBe(5);
    expect(rows.map((r) => r?.textContent)).toEqual(['Main card', 'Everyday card', 'Cash in hand', 'Savings bond', 'Bella']);
  });

  it('leaves out an empty group', async () => {
    const { panel } = await open([BELLA, MAIN]);
    const groups = within(panel).getAllByRole('group');
    expect(groups).toHaveLength(2);
    expect(groups[0]).toHaveAccessibleName('Bank accounts');
    expect(groups[1]).toHaveAccessibleName('People who owe me');
    expect(within(panel).queryByText('Cash')).toBeNull();
    expect(within(panel).queryByText('Investments')).toBeNull();
  });

  it('shows no amounts', async () => {
    const { panel } = await open();
    expect(panel.textContent).not.toMatch(/\d|₴|\$/);
  });

  it('checks a box by the choice and, without an entry, by the kind', async () => {
    const { boxes } = await open();
    // Main, Everyday (switched off), Cash, Savings bond, Bella
    expect(boxes.map((b) => (b as HTMLInputElement).checked)).toEqual([true, false, true, false, false]);
  });

  it('a tick calls onChange at once, with no Save button', async () => {
    const { onChange, panel } = await open();
    await userEvent.click(within(panel).getByRole('checkbox', { name: 'Bella' }));
    expect(onChange).toHaveBeenLastCalledWith('p-bella', true);
    await userEvent.click(within(panel).getByRole('checkbox', { name: 'Main card' }));
    expect(onChange).toHaveBeenLastCalledWith('b-main', false);
    expect(onChange).toHaveBeenCalledTimes(2);
    expect(within(panel).queryByRole('button', { name: /save/i })).toBeNull();
    expect(screen.queryByRole('dialog')).not.toBeNull();
  });
});

describe('SidebarAccountPicker: focus and closing', () => {
  it('puts the focus on the select when it opens', async () => {
    const { panel } = await open();
    expect(bigSelect(panel)).toHaveFocus();
  });

  it('Escape closes it and puts the focus on "Choose"', async () => {
    const { button } = await open();
    await userEvent.keyboard('{Escape}');
    closed();
    expect(button).toHaveFocus();
    expect(button).toHaveAttribute('aria-expanded', 'false');
  });

  it('Tab in the middle moves to the next checkbox and leaves it open', async () => {
    const { boxes } = await open();
    act(() => boxes[0].focus());
    await userEvent.tab();
    expect(boxes[1]).toHaveFocus();
    expect(screen.queryByRole('dialog')).not.toBeNull();
  });

  it('Tab on the last checkbox closes it and puts the focus on "Choose"', async () => {
    const { button, boxes } = await open();
    act(() => boxes[boxes.length - 1].focus());
    await userEvent.tab();
    closed();
    expect(button).toHaveFocus();
  });

  it('Shift+Tab on the first checkbox goes to the select', async () => {
    const { panel, boxes } = await open();
    act(() => boxes[0].focus());
    await userEvent.tab({ shift: true });
    expect(screen.queryByRole('dialog'), 'the panel').not.toBeNull();
    expect(bigSelect(panel)).toHaveFocus();
  });

  it('Shift+Tab on the select closes it and puts the focus on "Choose"', async () => {
    const { button, panel } = await open();
    act(() => bigSelect(panel).focus());
    await userEvent.tab({ shift: true });
    closed();
    expect(button).toHaveFocus();
  });

  it('a second press on "Choose" closes it', async () => {
    const { button } = await open();
    await userEvent.click(button);
    closed();
    expect(button).toHaveAttribute('aria-expanded', 'false');
  });

  it('a press outside closes it and does not move the focus to "Choose"', async () => {
    const { button } = await open();
    const outside = screen.getByRole('button', { name: 'Outside' });
    await userEvent.click(outside);
    closed();
    expect(outside).toHaveFocus();
    expect(button).not.toHaveFocus();
  });

  it('a press on empty space closes it and leaves "Choose" without the focus', async () => {
    const { button } = await open();
    fireEvent.pointerDown(document.body);
    fireEvent.mouseDown(document.body);
    closed();
    expect(button).not.toHaveFocus();
  });

  it("a press on the card's link does not close it", async () => {
    await open();
    await userEvent.click(screen.getByRole('link', { name: 'Card link' }));
    expect(screen.queryByRole('dialog')).not.toBeNull();
  });
});

const OPTIONS = ['Total', 'Bank accounts', 'Cash', 'Investments', 'Owed to me'];
const option = (name: string) => screen.getByRole('option', { name });

describe('SidebarAccountPicker: the big number', () => {
  it('has a visible heading "Big number" between the title and the groups, outside any group', async () => {
    const { panel } = await open();
    const heading = within(panel).queryByText('Big number', { selector: '.side-pick-group-title' });
    expect(heading, 'the heading').not.toBeNull();
    const h = heading as HTMLElement;
    expect(h).toBeVisible();
    expect(h.closest('[role="group"]')).toBeNull();
    expect(bigSelect(panel).closest('[role="group"]')).toBeNull();
    const title = within(panel).getByText('Shown in the sidebar');
    const firstGroup = within(panel).getAllByRole('group')[0];
    const follows = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(follows(title, h)).toBe(true);
    expect(follows(h, bigSelect(panel))).toBe(true);
    expect(follows(bigSelect(panel), firstGroup)).toBe(true);
  });

  it('offers all five numbers in order, also with only a bank account', async () => {
    const { panel } = await open([MAIN]);
    await userEvent.click(bigSelect(panel));
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(OPTIONS);
  });

  it('shows the number it is given', async () => {
    const { panel } = await open(ALL, { initial: 'debt' });
    expect(bigSelect(panel)).toHaveTextContent('Owed to me');
  });

  it('a pick by mouse calls onNumber and keeps the panel open', async () => {
    const onNumber = vi.fn();
    const { panel, onChange } = await open(ALL, { onNumber });
    await userEvent.click(bigSelect(panel));
    await userEvent.click(option('Investments'));
    expect(onNumber.mock.calls).toEqual([['investment']]);
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(screen.queryByRole('dialog'), 'the panel').not.toBeNull();
    expect(bigSelect(panel)).toHaveTextContent('Investments');
  });

  it('a mousedown on the list itself does not close the panel', async () => {
    const { panel } = await open();
    await userEvent.click(bigSelect(panel));
    fireEvent.mouseDown(screen.getByRole('listbox'));
    expect(screen.queryByRole('dialog'), 'the panel').not.toBeNull();
  });

  it('a pick by keys calls onNumber and keeps the panel open', async () => {
    const onNumber = vi.fn();
    const { panel } = await open(ALL, { onNumber });
    act(() => bigSelect(panel).focus());
    await userEvent.keyboard('{Enter}{ArrowDown}{Enter}');
    expect(onNumber.mock.calls).toEqual([['bank']]);
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(screen.queryByRole('dialog'), 'the panel').not.toBeNull();
    expect(bigSelect(panel)).toHaveFocus();
  });

  it('Escape closes only the list, the next Escape closes the panel', async () => {
    const { panel, button } = await open();
    await userEvent.click(bigSelect(panel));
    expect(screen.queryByRole('listbox')).not.toBeNull();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(screen.queryByRole('dialog'), 'the panel').not.toBeNull();
    await userEvent.keyboard('{Escape}');
    closed();
    expect(button).toHaveFocus();
  });
});

// Placement. jsdom has no layout: sizes, the anchor's box and the spacing tokens are given here.
const VW = 1200;
const SPACE: Record<string, string> = { '--s1': '4px', '--s2': '8px', '--s4': '16px' };
let observed: Element[] = [];

function layout({ vh, top, height }: { vh: number; top: number; height: number }) {
  const real = window.getComputedStyle.bind(window);
  vi.spyOn(window, 'getComputedStyle').mockImplementation((el, pseudo) => {
    const style = real(el, pseudo);
    const get = style.getPropertyValue.bind(style);
    style.getPropertyValue = (p: string) => SPACE[p] ?? get(p);
    return style;
  });
  Object.defineProperty(document.documentElement, 'clientWidth', { configurable: true, value: VW });
  Object.defineProperty(document.documentElement, 'clientHeight', { configurable: true, value: vh });
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', { configurable: true, get: () => height });
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, get: () => 260 });
  const card = document.createElement('div');
  card.getBoundingClientRect = () => ({ top, bottom: top + 100, left: 12, right: 212, width: 200, height: 100, x: 12, y: top, toJSON: () => ({}) });
  document.body.appendChild(card);
  return card;
}

function popover(card: HTMLElement, side?: 'right') {
  render(
    <AnchoredPopover anchor={{ current: card }} label="Placed" side={side}>
      x
    </AnchoredPopover>,
  );
  return screen.getByRole('dialog', { name: 'Placed' });
}

describe('AnchoredPopover placement', () => {
  beforeEach(() => {
    observed = [];
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe(el: Element) {
          observed.push(el);
        }
        unobserve() {}
        disconnect() {}
      },
    );
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    for (const key of ['clientWidth', 'clientHeight']) Reflect.deleteProperty(document.documentElement, key);
    for (const key of ['offsetHeight', 'offsetWidth']) Reflect.deleteProperty(HTMLElement.prototype, key);
    document.body.innerHTML = '';
  });

  it('side right: --s4 to the right of the anchor, level with its top', () => {
    const el = popover(layout({ vh: 800, top: 100, height: 300 }), 'right');
    expect(el.style.left).toBe('228px');
    expect(el.style.top).toBe('100px');
    expect(el.style.maxHeight).toBe('784px');
    expect(el.style.overflowY).toBe('auto');
  });

  it("side right near the window's bottom: moved up, --s2 kept below", () => {
    const el = popover(layout({ vh: 800, top: 700, height: 300 }), 'right');
    expect(el.style.top).toBe('492px');
    expect(el.style.left).toBe('228px');
  });

  it('side right in a window lower than the panel: top stays --s2 and the panel scrolls', () => {
    const el = popover(layout({ vh: 200, top: 100, height: 300 }), 'right');
    expect(el.style.top).toBe('8px');
    expect(el.style.maxHeight).toBe('184px');
    expect(el.style.overflowY).toBe('auto');
  });

  it('side right: the ResizeObserver watches the anchor as well as the panel', () => {
    const card = layout({ vh: 800, top: 100, height: 300 });
    const el = popover(card, 'right');
    expect(observed).toContain(el);
    expect(observed).toContain(card);
  });

  it('without side the style and the observed elements are as before', () => {
    const el = popover(layout({ vh: 800, top: 100, height: 300 }));
    expect(el.getAttribute('style')).toBe('position: fixed; left: 12px; top: 204px; bottom: auto;');
    expect(observed).toEqual([el]);
    fireEvent(window, new Event('resize'));
    expect(el.style.maxHeight).toBe('');
    expect(el.style.overflowY).toBe('');
  });
});
