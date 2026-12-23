import type { AccountRow } from '../api';
import { balance } from '../format';

export function CashCard({ cash, sum }: { cash: AccountRow | null; sum: string; token: string | null }) {
  return (
    <section className="panel panel-plain" aria-labelledby="acct-cash">
      <div className="panel-head">
        <h2 id="acct-cash">Cash</h2>
        <span className="num panel-head-end acct-sum">{sum}</span>
      </div>
      <ul className="acct-list">
        <li className="acct-row" data-testid="cash-account">
          <span className="acct-name acct-label">Cash in hand</span>
          <span className="num acct-amount">{cash?.balance != null ? balance(cash.balance, cash.currency) : '—'}</span>
        </li>
      </ul>
    </section>
  );
}
