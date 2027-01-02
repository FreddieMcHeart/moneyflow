import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { en } from '../en';

const t = en.cash;

describe('cash texts (MF-58/T4)', () => {
  it.each([
    ['spending', 'Spending', "Counts as spending in this cycle's budget"],
    ['income', 'Income', "Counts as income in this cycle's budget"],
    ['correction', 'Correction', 'Changes cash and the total, not the budget'],
  ] as const)('the kind %s', (kind, label, note) => {
    expect(t.kinds[kind]).toBe(label);
    expect(t.notes[kind]).toBe(note);
    expect(t.saved[kind]('5.00 ₴')).toBe(`Cash saved, 5.00 ₴ ${kind}`);
    const { container } = render(<p>{t.undoLine[kind]('5 Jan', '+5.00 ₴', (words) => <span className="num">{words}</span>)}</p>);
    expect(container.textContent).toBe(`5 Jan: ${kind}, +5.00 ₴`);
    expect(container.querySelector('.num')?.textContent).toBe('+5.00 ₴');
  });

  it('less or more than the app has', () => {
    expect(t.less('5.00 ₴')).toBe('5.00 ₴ less than the app has. What was it?');
    expect(t.more('5.00 ₴')).toBe('5.00 ₴ more than the app has. What was it?');
  });
});
