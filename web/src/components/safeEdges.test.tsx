import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useRef } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { AnchoredPopover } from './AnchoredPopover';
import { Select } from './Select';

// MF-56/T6: a list or a panel stays clear of the clock and the home bar. The insets reach the page as the scroll padding of html.
const WINDOW = 800;
let anchorTop = 0;
let panelHeight = 0;

function insets(top: string, bottom: string) {
  const real = window.getComputedStyle.bind(window);
  vi.spyOn(window, 'getComputedStyle').mockImplementation((el, pseudo) => {
    const s = real(el, pseudo);
    if (el !== document.documentElement) return s;
    return new Proxy(s, { get: (t, k) => (k === 'scrollPaddingTop' ? top : k === 'scrollPaddingBottom' ? bottom : Reflect.get(t, k, t)) });
  });
}

beforeEach(() => {
  vi.spyOn(document.documentElement, 'clientHeight', 'get').mockReturnValue(WINDOW);
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(() => panelHeight);
  vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockImplementation(() => panelHeight);
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(() => new DOMRect(100, anchorTop, 200, 30));
});
afterEach(() => {
  vi.restoreAllMocks();
});

function Panel({ side }: { side?: 'right' }) {
  const anchor = useRef<HTMLButtonElement>(null);
  return (
    <>
      <button ref={anchor}>open</button>
      <AnchoredPopover anchor={anchor} label="Panel" side={side}>text</AnchoredPopover>
    </>
  );
}
const panel = () => screen.getByRole('dialog', { name: 'Panel' });

it('a panel beside its anchor starts under the clock and is no taller than the space between the insets', () => {
  insets('32px', '20px');
  anchorTop = 5;
  panelHeight = 2000;
  render(<Panel side="right" />);
  expect(panel().style.top).toBe('32px');
  expect(panel().style.maxHeight).toBe('748px');
});

it('a panel beside a low anchor ends above the home bar', () => {
  insets('32px', '20px');
  anchorTop = 760;
  panelHeight = 300;
  render(<Panel side="right" />);
  expect(panel().style.top).toBe('480px');
});

it('a panel opens up when only the home bar is left below', () => {
  insets('32px', '20px');
  anchorTop = 660; // 110px to the window's edge, 90px to the home bar
  panelHeight = 100;
  render(<Panel />);
  expect(panel().style.bottom).toBe('140px');
  expect(panel().style.top).toBe('auto');
});

it('a select list opens up when only the home bar is left below', async () => {
  insets('32px', '20px');
  anchorTop = 660;
  panelHeight = 100;
  render(<Select label="Person" value="a" options={[{ value: 'a', label: 'Alex' }]} onChange={() => {}} />);
  await userEvent.click(screen.getByRole('combobox', { name: 'Person' }));
  expect(screen.getByRole('listbox').className).toContain('is-up');
});

it('opens down when the room above ends at the clock and is no bigger', () => {
  insets('40px', '0px');
  anchorTop = 400; // 400px above, 360px of it under the clock's edge; 370px below
  panelHeight = 380;
  render(<Panel />);
  expect(panel().style.top).toBe('430px');
});

it('with no insets everything is where it was', () => {
  insets('auto', 'auto');
  anchorTop = 660;
  panelHeight = 100;
  render(<Panel />);
  expect(panel().style.top).toBe('690px');
  expect(panel().style.bottom).toBe('auto');
});
