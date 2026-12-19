import { screen, within } from '@testing-library/react';

// Structural type: satisfied by both the userEvent default export and userEvent.setup().
export type SelectUser = {
  click(element: Element): Promise<unknown>;
  keyboard(keys: string): Promise<unknown>;
};

/** Click the trigger, then click the option (role 'option', exact name) inside the open listbox. */
export async function pickOption(user: SelectUser, combobox: HTMLElement, label: string): Promise<void> {
  await user.click(combobox);
  const listbox = screen.getByRole('listbox');
  await user.click(within(listbox).getByRole('option', { name: label }));
}

/** Open the combobox, read the option labels from its listbox, close it again with Escape. */
export async function listOptions(user: SelectUser, combobox: HTMLElement): Promise<(string | null)[]> {
  await user.click(combobox);
  const names = within(screen.getByRole('listbox'))
    .getAllByRole('option')
    .map((o) => o.textContent);
  await user.keyboard('{Escape}');
  return names;
}
