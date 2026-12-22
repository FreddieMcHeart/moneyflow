import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { getAccounts, type AccountRow } from '../api';
import { balance, isNegative } from '../format';
import { useCurrencyQuery } from './nav';

const shown = (a: AccountRow): boolean => a.kind === 'bank' || a.kind === 'cash';

function Line({ row }: { row: AccountRow }) {
  return (
    <div className="side-bal-line">
      <span className="side-bal-name">{row.name}</span>
      {row.stale ? <span className="chip chip-over">old</span> : null}
      {row.balance === null ? (
        <span className="side-bal-amount side-bal-none">No balance</span>
      ) : (
        <span className={isNegative(row.balance) ? 'side-bal-amount num acct-over' : 'side-bal-amount num'}>{balance(row.balance, row.currency)}</span>
      )}
    </div>
  );
}

export function SidebarBalances() {
  const to = '/accounts' + useCurrencyQuery();
  // errorUpdateCount, not isError: a retry with no data goes back to pending and the link would blink out
  const { data, errorUpdateCount } = useQuery({ queryKey: ['accounts'], queryFn: getAccounts });
  if (!data) {
    return errorUpdateCount > 0 ? (
      <div className="side-bal">
        <Link className="side-bal-link" to={to} aria-label="Accounts, balances didn't load">
          Balances didn't load
        </Link>
      </div>
    ) : null;
  }
  const total = balance(data.total.amount, data.total.currency);
  const out = data.total.left_out.length;
  const hidden = data.accounts.filter((a) => !shown(a));
  const old = hidden.filter((a) => a.stale).length;
  return (
    <div className="side-bal">
      <Link className="side-bal-link" to={to} aria-label={'Accounts, total ' + total + (out ? `, ${out} not counted` : '')}>
        <div className="side-bal-head">
          <span className="side-bal-label">Total</span>
          {out ? <span className="side-bal-out">{out} not counted</span> : null}
        </div>
        <div className="side-bal-total num">{total}</div>
        {/* tabIndex -1: a scrolling box must not become a tab stop of its own */}
        <div className="side-bal-lines" tabIndex={-1}>
          {data.accounts.filter(shown).map((a) => (
            <Line key={a.id} row={a} />
          ))}
        </div>
      </Link>
      {hidden.length ? (
        <div className="side-bal-last">
          <span className="side-bal-more">
            +{hidden.length} more{old ? `, ${old} old` : ''}
          </span>
        </div>
      ) : null}
    </div>
  );
}
