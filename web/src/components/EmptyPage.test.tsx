import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { EmptyPage } from './EmptyPage';

const draw = () =>
  render(
    <EmptyPage icon={<svg data-testid="icon" />} title="Mock title" lines={['First line.', 'Second line.']}>
      <button type="button">Mock action</button>
    </EmptyPage>,
  );

describe('EmptyPage (MF-50/T5 B0)', () => {
  it('is a section.panel.empty-page named by its h2', () => {
    draw();
    const c = screen.getByRole('region', { name: 'Mock title' });
    expect(c.tagName).toBe('SECTION');
    expect(c).toHaveClass('panel', 'empty-page');
    const h = screen.getByRole('heading', { level: 2, name: 'Mock title' });
    expect(h).toHaveClass('empty-title');
    expect(c).toHaveAttribute('aria-labelledby', h.id);
  });

  it('puts the icon in .empty-icon, hidden from readers', () => {
    draw();
    const holder = screen.queryByTestId('icon')?.closest('.empty-icon');
    expect(holder).toBeTruthy();
    expect(holder).toHaveAttribute('aria-hidden', 'true');
  });

  it('draws each line as its own p.empty-line, in order', () => {
    const { container } = draw();
    const lines = Array.from(container.querySelectorAll('p.empty-line'), (p) => p.textContent);
    expect(lines).toEqual(['First line.', 'Second line.']);
  });

  it('draws the children after the lines, inside the section', () => {
    const { container } = draw();
    const button = screen.queryByRole('button', { name: 'Mock action' });
    expect(button).not.toBeNull();
    expect(container.querySelector('section')).toContainElement(button);
    const last = container.querySelectorAll('p.empty-line')[1] as Element;
    expect(last.compareDocumentPosition(button as Element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('works with no children', () => {
    render(<EmptyPage icon={null} title="Mock title" lines={['Only line.']} />);
    expect(screen.getByRole('region', { name: 'Mock title' })).toHaveTextContent('Only line.');
  });
});
