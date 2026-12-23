// @ts-expect-error node typings are not installed in this project; vitest runs in node
import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';

const appCss: string = readFileSync('src/styles/app.css', 'utf8');

it('the account panel hides with the sidebar when the window gets phone narrow', () => {
  expect(appCss).toMatch(/@media \(max-width: 639px\) \{[^@]*\n\s+\.sidebar \{ display: none; \}[^@]*\.popover-panel:has\(> \.side-pick\) \{ display: none; \}/);
});
