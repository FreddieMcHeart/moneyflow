import { useQuery } from '@tanstack/react-query';
import { useRef } from 'react';
import { Link } from 'react-router-dom';
import { KIND_NAMES, kindSum } from '../accountKinds';
import { getAccounts, type AccountRow } from '../api';
import { balance, isNegative } from '../format';
import { useTexts } from '../i18n';
import { isShown, useSidebarAccounts, useSidebarNumber } from '../sidebarAccounts';
import { printedTotal, useWithDebts } from '../withDebts';
import { printedBalance, useWithLimit } from '../withLimit';
import { useCurrencyQuery } from './nav';
import { SidebarAccountPicker } from './SidebarAccountPicker';

function Line({ row }: { row: AccountRow }) {
  const t = useTexts();
  const [choice] = useWithLimit();
  const { amount, withLimit } = printedBalance(row, choice);
  return (
    <div className="side-bal-line">
      <span className="side-bal-name">{row.name}</span>
      {withLimit ? <span className="side-bal-limit">{t.balances.withLimit}</span> : null}
      {row.stale ? <span className="chip chip-over">{t.balances.old}</span> : null}
      {amount === null ? (
        <span className="side-bal-amount side-bal-none">{t.balances.none}</span>
      ) : (
        <span className={isNegative(amount) ? 'side-bal-amount num acct-over' : 'side-bal-amount num'}>{balance(amount, row.currency)}</span>
      )}
    </div>
  );
}

export function SidebarBalances() {
  const t = useTexts();
  const to = '/accounts' + useCurrencyQuery();
  // errorUpdateCount, not isError: a retry with no data goes back to pending and the link would blink out
  const { data, errorUpdateCount } = useQuery({ queryKey: ['accounts'], queryFn: getAccounts });
  const [choice, setShown] = useSidebarAccounts();
  const [number, setNumber] = useSidebarNumber();
  const [withDebts] = useWithDebts();
  const card = useRef<HTMLDivElement>(null);
  if (!data) {
    return errorUpdateCount > 0 ? (
      <div className="side-bal">
        <Link className="side-bal-link" to={to} aria-label={t.balances.failedLabel}>
          {t.balances.failed}
        </Link>
      </div>
    ) : null;
  }
  const kind = KIND_NAMES.find(([k]) => k === number);
  const label = kind ? kind[1] : t.balances.total;
  const total = printedTotal(data.total, withDebts);
  const sum = kind ? kindSum(data.total, kind[0]) : balance(total.amount, data.total.currency);
  const without = !kind && total.leftOut !== null;
  const out = data.total.left_out.filter((id) => !kind || data.accounts.some((a) => a.id === id && a.kind === kind[0])).length;
  const hidden = data.accounts.filter((a) => !isShown(a, choice));
  const old = hidden.filter((a) => a.stale).length;
  return (
    <div className="side-bal" ref={card}>
      <Link className="side-bal-link" to={to} aria-label={t.balances.linkLabel(label, sum, without, out)}>
        <div className="side-bal-head">
          <span className="side-bal-label">{label}</span>
          {out ? <span className="side-bal-out">{t.balances.notCounted(out)}</span> : null}
        </div>
        <div className="side-bal-sum">
          <div className="side-bal-total num">{sum}</div>
          {without ? <span className="side-bal-without">{t.balances.withoutDebts}</span> : null}
        </div>
        {/* tabIndex -1: a scrolling box must not become a tab stop of its own */}
        <div className="side-bal-lines" tabIndex={-1}>
          {data.accounts
            .filter((a) => isShown(a, choice))
            .map((a) => (
              <Line key={a.id} row={a} />
            ))}
        </div>
      </Link>
      {data.accounts.length ? (
        <div className="side-bal-last">
          {hidden.length ? (
            <span className="side-bal-more">
              {t.balances.more(hidden.length, old)}
            </span>
          ) : null}
          <SidebarAccountPicker accounts={data.accounts} choice={choice} onChange={setShown} anchor={card} number={number} onNumber={setNumber} />
        </div>
      ) : null}
    </div>
  );
}
