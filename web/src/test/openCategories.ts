import { fireEvent } from '@testing-library/react';

// Categories in "Plan vs actual" start folded: click each folded name button, so the lines are in the DOM.
export function openCategories(): void {
  for (const b of document.querySelectorAll('button.row-open[aria-expanded="false"]')) fireEvent.click(b);
}
