import { render, screen } from '@testing-library/react';
import type { ComponentType } from 'react';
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

  it('with no action has no button', () => {
    // the cast: the two action props become optional in MF-54/T4
    const Bare = Toast as ComponentType<{ message: string; onDismiss: () => void }>;
    render(<Bare message="A load is already going" onDismiss={() => undefined} />);
    expect(screen.getByRole('status').textContent).toBe('A load is already going');
    expect(screen.queryByRole('button')).toBeNull();
  });
});
