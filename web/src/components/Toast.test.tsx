import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Toast } from './Toast';

describe('Toast', () => {
  it('shows a hidden dot before the message and adds no text to the status', () => {
    render(<Toast message="Line closed" actionLabel="Undo" onAction={() => undefined} onDismiss={() => undefined} />);
    const status = screen.getByRole('status');
    const first = status.firstElementChild;
    expect(first).toHaveClass('toast-dot');
    expect(first).toHaveAttribute('aria-hidden', 'true');
    expect(status.textContent).toBe('Line closedUndo');
  });
});
