import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { accounts as t } from './accounts';

describe('English texts of Accounts (MF-58/T4)', () => {
  it('has its own words for each way of a transfer and each empty choice', () => {
    expect([t.lent, t.paidBack, t.putIn, t.takenOut]).toEqual(['Lent in cash', 'Paid back in cash', 'Put in from cash', 'Taken out to cash']);
    expect([t.chooseInvestment, t.choosePerson]).toEqual(['Choose an investment', 'Choose a person']);
  });

  it('adds the hryvnia words to the own money only when there are some', () => {
    expect(t.ownMoneyLine('10.00 $', null)).toBe('Own money 10.00 $');
    expect(t.ownMoneyLine('10.00 $', 'no rate, not in the total')).toBe('Own money 10.00 $, no rate, not in the total');
  });

  it('puts the amount of an undone transfer in its own tag', () => {
    const line = t.undoTransferLine('2099-01-05', 'Cash', 'Sam', '10.00 ₴', (sum) => <b>{sum}</b>);
    const { container } = render(<p>{line}</p>);
    expect(container.innerHTML).toBe('<p>2099-01-05: Cash to Sam, <b>10.00 ₴</b></p>');
  });
});
