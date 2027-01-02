import '@testing-library/jest-dom/vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Switch } from './Switch';

const LABEL = 'Include owed to me';

function draw(checked: boolean) {
  const onChange = vi.fn();
  render(<Switch label={LABEL} checked={checked} onChange={onChange} />);
  const found = screen.queryByRole('switch', { name: LABEL });
  expect(found, 'switch ' + LABEL).not.toBeNull();
  return { el: found as HTMLElement, onChange };
}

afterEach(cleanup);

describe('Switch', () => {
  it.each([true, false])('is a switch named by its label, checked=%s', (checked) => {
    const { el } = draw(checked);
    expect((el as HTMLInputElement).checked).toBe(checked);
  });

  it.each([true, false])('a click on a switch with checked=%s asks for the opposite', async (checked) => {
    const { el, onChange } = draw(checked);
    await userEvent.click(el);
    expect(onChange.mock.calls).toEqual([[!checked]]);
  });

  it('works by keyboard: Tab reaches it and Space flips it', async () => {
    const { el, onChange } = draw(true);
    await userEvent.tab();
    expect(el).toHaveFocus();
    await userEvent.keyboard(' ');
    expect(onChange.mock.calls).toEqual([[false]]);
  });
});
