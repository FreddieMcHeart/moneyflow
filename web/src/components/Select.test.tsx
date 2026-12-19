import '@testing-library/jest-dom/vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { Select, type SelectOption } from './Select';

const FRUIT: SelectOption[] = [
  { value: 'apple', label: 'Apple' },
  { value: 'banana', label: 'Banana' },
  { value: 'blueberry', label: 'Blueberry' },
  { value: 'cherry', label: 'Cherry' },
];

function setup(over: Partial<React.ComponentProps<typeof Select>> = {}) {
  const onChange = vi.fn();
  const user = userEvent.setup();
  const utils = render(
    <>
      <button type="button">before</button>
      <Select label="Fruit" value="banana" options={FRUIT} onChange={onChange} {...over} />
      <button type="button">after</button>
    </>,
  );
  const trigger = screen.getByRole('combobox', { name: 'Fruit' });
  return { user, onChange, trigger, ...utils };
}

const activeText = (trigger: HTMLElement) => {
  const id = trigger.getAttribute('aria-activedescendant');
  return id ? (document.getElementById(id)?.textContent ?? null) : null;
};
const isOpen = () => screen.queryByRole('listbox') !== null;

describe('Select roles and state', () => {
  it('trigger is a button combobox with aria-haspopup=listbox, showing the selected label', () => {
    const { trigger } = setup();
    expect(trigger.tagName).toBe('BUTTON');
    expect(trigger).toHaveAttribute('type', 'button');
    expect(trigger).toHaveAttribute('aria-haspopup', 'listbox');
    expect(trigger).toHaveTextContent('Banana');
  });

  it('renders no native <select> element, open or closed', async () => {
    const { user, trigger, container } = setup();
    expect(container.querySelector('select')).toBeNull();
    await user.click(trigger);
    expect(container.querySelector('select')).toBeNull();
    expect(document.querySelector('select')).toBeNull();
  });

  it('aria-expanded flips with the listbox, and aria-controls points at it', async () => {
    const { user, trigger } = setup();
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(isOpen()).toBe(false);
    await user.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    const listbox = screen.getByRole('listbox');
    expect(trigger.getAttribute('aria-controls')).toBe(listbox.id);
    expect(listbox.id).not.toBe('');
    await user.keyboard('{Escape}');
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
  });

  it('lists every option in order while open', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    expect(within(screen.getByRole('listbox')).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Apple',
      'Banana',
      'Blueberry',
      'Cherry',
    ]);
  });

  it('only the chosen option has aria-selected=true, and only it shows a check mark', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    const options = screen.getAllByRole('option');
    expect(options.map((o) => o.getAttribute('aria-selected'))).toEqual(['false', 'true', 'false', 'false']);
    expect(screen.getAllByTestId('select-check')).toHaveLength(1);
    expect(within(screen.getByRole('option', { name: 'Banana' })).getByTestId('select-check')).toBeInTheDocument();
  });

  it('aria-activedescendant follows the active option, and focus stays on the trigger', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    expect(activeText(trigger)).toBe('Banana');
    await user.keyboard('{ArrowDown}');
    expect(activeText(trigger)).toBe('Blueberry');
    await user.keyboard('{ArrowUp}{ArrowUp}');
    expect(activeText(trigger)).toBe('Apple');
    expect(trigger).toHaveFocus();
  });

  it('shows the placeholder when the value matches no option', () => {
    const { trigger } = setup({ value: 'nope', placeholder: 'Choose…' });
    expect(trigger).toHaveTextContent('Choose…');
    expect(trigger).not.toHaveTextContent('Apple');
  });

  it('shows the selected label, not the placeholder, when the value matches', () => {
    const { trigger } = setup({ value: 'cherry', placeholder: 'Choose…' });
    expect(trigger).toHaveTextContent('Cherry');
    expect(trigger).not.toHaveTextContent('Choose…');
  });

  it('passes autoFocus and className through to the trigger', () => {
    const { trigger } = setup({ autoFocus: true, className: 'al-select' });
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveClass('al-select');
  });
});

describe('Select colour dot', () => {
  it('draws a dot only for options that have a colour', async () => {
    const options: SelectOption[] = [
      { value: 'a', label: 'Food', colour: '#ff0000' },
      { value: 'b', label: 'Rent' },
      { value: 'c', label: 'Fun', colour: '#00ff00' },
    ];
    const { user, trigger } = setup({ value: 'a', options });
    await user.click(trigger);
    const food = screen.getByRole('option', { name: 'Food' });
    expect(within(food).getByTestId('select-dot')).toHaveStyle({ backgroundColor: '#ff0000' });
    expect(within(screen.getByRole('option', { name: 'Rent' })).queryByTestId('select-dot')).toBeNull();
    expect(within(screen.getByRole('option', { name: 'Fun' })).getByTestId('select-dot')).toHaveStyle({
      backgroundColor: '#00ff00',
    });
    expect(screen.getAllByTestId('select-dot')).toHaveLength(2);
  });

  it('draws no dot at all when no option has a colour', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    expect(screen.queryByTestId('select-dot')).toBeNull();
  });
});

describe('Select keyboard map: closed', () => {
  it('Tab and Shift+Tab move focus and open nothing', async () => {
    const { user, trigger } = setup();
    trigger.focus();
    await user.keyboard('{Tab}');
    expect(screen.getByRole('button', { name: 'after' })).toHaveFocus();
    await user.keyboard('{Shift>}{Tab}{/Shift}');
    expect(trigger).toHaveFocus();
    expect(isOpen()).toBe(false);
  });

  it.each([['Enter', '{Enter}'], ['Space', ' ']])('%s opens with the selected option active', async (_n, key) => {
    const { user, trigger } = setup();
    trigger.focus();
    await user.keyboard(key);
    expect(isOpen()).toBe(true);
    expect(activeText(trigger)).toBe('Banana');
  });

  it.each([['ArrowDown', '{ArrowDown}'], ['ArrowUp', '{ArrowUp}']])(
    '%s opens with the selected option active',
    async (_n, key) => {
      const { user, trigger } = setup();
      trigger.focus();
      await user.keyboard(key);
      expect(isOpen()).toBe(true);
      expect(activeText(trigger)).toBe('Banana');
    },
  );

  it('ArrowDown opens with the first option active when nothing is selected', async () => {
    const { user, trigger } = setup({ value: 'nope', placeholder: 'Choose…' });
    trigger.focus();
    await user.keyboard('{ArrowDown}');
    expect(isOpen()).toBe(true);
    expect(activeText(trigger)).toBe('Apple');
  });

  it.each(['Home', 'End', 'Escape', 'b'])('%s does nothing while closed', async (k) => {
    const { user, trigger, onChange } = setup();
    trigger.focus();
    await user.keyboard(k.length > 1 ? `{${k}}` : k);
    expect(isOpen()).toBe(false);
    expect(onChange).not.toHaveBeenCalled();
  });
});

describe('Select keyboard map: open', () => {
  it('Tab closes without picking and moves focus on', async () => {
    const { user, trigger, onChange } = setup();
    await user.click(trigger);
    await user.keyboard('{ArrowDown}{Tab}');
    expect(isOpen()).toBe(false);
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'after' })).toHaveFocus();
  });

  it('Shift+Tab closes without picking and moves focus back', async () => {
    const { user, trigger, onChange } = setup();
    await user.click(trigger);
    await user.keyboard('{Shift>}{Tab}{/Shift}');
    expect(isOpen()).toBe(false);
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'before' })).toHaveFocus();
  });

  it.each([['Enter', '{Enter}'], ['Space', ' ']])('%s picks the active option, closes, focus on trigger', async (_n, key) => {
    const { user, trigger, onChange } = setup();
    await user.click(trigger);
    await user.keyboard('{ArrowDown}');
    await user.keyboard(key);
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith('blueberry');
    expect(isOpen()).toBe(false);
    expect(trigger).toHaveFocus();
  });

  it('ArrowDown and ArrowUp move the active option', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    await user.keyboard('{ArrowDown}');
    expect(activeText(trigger)).toBe('Blueberry');
    await user.keyboard('{ArrowUp}');
    expect(activeText(trigger)).toBe('Banana');
  });

  it('ArrowDown on the last option and ArrowUp on the first do not wrap', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    await user.keyboard('{End}{ArrowDown}');
    expect(activeText(trigger)).toBe('Cherry');
    await user.keyboard('{Home}{ArrowUp}');
    expect(activeText(trigger)).toBe('Apple');
  });

  it('Home and End jump to the first and last option', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    await user.keyboard('{End}');
    expect(activeText(trigger)).toBe('Cherry');
    await user.keyboard('{Home}');
    expect(activeText(trigger)).toBe('Apple');
  });

  it('Escape closes, keeps the value, focus on trigger', async () => {
    const { user, trigger, onChange } = setup();
    await user.click(trigger);
    await user.keyboard('{ArrowDown}{Escape}');
    expect(isOpen()).toBe(false);
    expect(onChange).not.toHaveBeenCalled();
    expect(trigger).toHaveTextContent('Banana');
    expect(trigger).toHaveFocus();
  });

  it('typing a letter jumps to the next option starting with it, case-insensitive, cycling', async () => {
    const { user, trigger } = setup({ value: 'apple' });
    await user.click(trigger);
    await user.keyboard('b');
    expect(activeText(trigger)).toBe('Banana');
    await user.keyboard('B');
    expect(activeText(trigger)).toBe('Blueberry');
    await user.keyboard('c');
    expect(activeText(trigger)).toBe('Cherry');
  });

  it('typing a letter with no match leaves the active option where it was; it picks nothing', async () => {
    const { user, trigger, onChange } = setup();
    await user.click(trigger);
    await user.keyboard('z');
    expect(activeText(trigger)).toBe('Banana');
    expect(onChange).not.toHaveBeenCalled();
    expect(isOpen()).toBe(true);
  });

  it('has no filter box: typing does not add a textbox or hide options', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    await user.keyboard('ch');
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.queryByRole('searchbox')).toBeNull();
    expect(screen.getAllByRole('option')).toHaveLength(4);
  });
});

describe('Select pointer map', () => {
  it('click on the trigger opens, a second click closes', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    expect(isOpen()).toBe(true);
    await user.click(trigger);
    expect(isOpen()).toBe(false);
  });

  it('click on an option picks it and closes', async () => {
    const { user, trigger, onChange } = setup();
    await user.click(trigger);
    await user.click(screen.getByRole('option', { name: 'Cherry' }));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith('cherry');
    expect(isOpen()).toBe(false);
  });

  it('click outside closes and keeps the value', async () => {
    const { user, trigger, onChange } = setup();
    await user.click(trigger);
    await user.click(screen.getByRole('button', { name: 'after' }));
    expect(isOpen()).toBe(false);
    expect(onChange).not.toHaveBeenCalled();
    expect(trigger).toHaveTextContent('Banana');
  });
});

describe('Select disabled', () => {
  it('sets disabled on the trigger and opens no popup on click', async () => {
    const { user, trigger } = setup({ disabled: true });
    expect(trigger).toBeDisabled();
    await user.click(trigger);
    expect(isOpen()).toBe(false);
  });

  it.each(['{Enter}', ' ', '{ArrowDown}', '{ArrowUp}'])('opens no popup on key %j', async (key) => {
    const { user, trigger, onChange } = setup({ disabled: true });
    trigger.focus();
    await user.keyboard(key);
    expect(isOpen()).toBe(false);
    expect(onChange).not.toHaveBeenCalled();
  });
});

describe('Select re-pick (MF-38/T4 review)', () => {
  it('picking the option that is already selected does not call onChange, like a native select', async () => {
    const { user, onChange, trigger } = setup();
    await user.click(trigger);
    await user.click(screen.getByRole('option', { name: 'Banana' }));
    await user.keyboard('{Enter}');
    await user.keyboard('{Enter}');
    expect(onChange).not.toHaveBeenCalled();
  });
});


describe('Select inside a clipping parent (MF-38/T4 browser check)', () => {
  it('positions the list fixed against the trigger, so an overflow parent cannot cut it', async () => {
    const { user, trigger } = setup();
    await user.click(trigger);
    expect(screen.getByRole('listbox')).toHaveStyle({ position: 'fixed' });
  });
});
