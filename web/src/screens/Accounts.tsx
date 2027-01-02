import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { KIND_NAMES, kindSum } from '../accountKinds';
import { getAccounts, getTransfers, recordTransfer, undoTransfer } from '../api';
import type { AccountRow, AccountsTotal, TransferRow } from '../api';
import { MONTHS, approx, balance, baseCurrency, currencySign, isNegative, isZero, plain, typedAmount, uahExact } from '../format';
import { BankLoad } from '../components/BankLoad';
import { Select } from '../components/Select';
import { Switch } from '../components/Switch';
import { QueryState } from '../QueryState';
import { printedTotal, useWithDebts } from '../withDebts';
import { printedBalance, useWithLimit } from '../withLimit';
import { SectionHead, Segmented, UndoDialog, errorText, useRefresh } from './accountParts';
import { CashCard } from './CashCard';

const LENT = 'Lent in cash';
const PAID = 'Paid back in cash';
const PUT_IN = 'Put in from cash';
const TAKEN_OUT = 'Taken out to cash';

const today = (): string => {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};

const day = (month: number, date: number): string => `${date} ${MONTHS[month]}`;

// The rate date is a calendar day: going through Date would move it west of UTC.
const rateDay = (iso: string): string => {
  const [, month, date] = iso.split('-').map(Number);
  return day(month - 1, date);
};

const readAt = (iso: string): string => {
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, '0');
  return `${day(d.getMonth(), d.getDate())}, ${p(d.getHours())}:${p(d.getMinutes())}`;
};

function TotalCard({ total, accounts }: { total: AccountsTotal; accounts: AccountRow[] }) {
  const names = new Map(accounts.map((a) => [a.id, a.name]));
  const note = [
    ...total.rates.map((r) => `${r.currency} at ${r.rate}, NBU rate of ${rateDay(r.date)}.`),
    'Budget accounts only. Investments are counted at money put in, not at market value.',
    ...(total.left_out.length ? [`Not counted: ${total.left_out.map((id) => names.get(id) ?? id).join(', ')}.`] : []),
  ].join(' ');
  const [withDebts, setWithDebts] = useWithDebts();
  const { amount, debts, leftOut } = printedTotal(total, withDebts);
  const title = <h2 id="acct-total">Total</h2>;
  return (
    <section className="panel panel-plain acct-total" aria-labelledby="acct-total">
      {debts === null ? null : (
        <div className="acct-total-head">
          {title}
          <Switch label="Include owed to me" checked={withDebts} onChange={setWithDebts} />
        </div>
      )}
      <div>
        {debts === null ? title : null}
        <p className="num acct-big">{balance(amount, total.currency)}</p>
        {debts === null ? null : (
          // Keeps its place while the switch is on, so the tiles don't move
          <p
            className={'stat-note acct-without' + (leftOut === null ? ' acct-held' : '')}
            aria-hidden={leftOut === null || undefined}
            data-testid={leftOut === null ? undefined : 'total-without'}
          >
            without {balance(debts, total.currency)} owed to me
          </p>
        )}
      </div>
      <div className="acct-tiles">
        {KIND_NAMES.map(([kind, label]) => (
          <div key={kind} className="acct-tile" data-testid="total-tile">
            <span className="stat-note">{label}</span>
            <span className="num acct-sum">{kindSum(total, kind)}</span>
          </div>
        ))}
      </div>
      <p className="stat-note acct-total-note" data-testid="total-note">
        {note}
      </p>
    </section>
  );
}

function BankRow({ row }: { row: AccountRow }) {
  const known = row.balance !== null;
  const [choice, setWithLimit] = useWithLimit();
  const { amount, withLimit } = printedBalance(row, choice);
  const hryvnia = row.currency === baseCurrency() ? null : row.balance_uah === null ? 'no rate, not in the total' : approx(uahExact(row.balance_uah));
  return (
    <li className="acct-row" data-testid="bank-account">
      <div className="acct-name">
        <div className="acct-title">
          <span className="acct-label">{row.name}</span>
          {row.stale ? <span className="chip chip-over">old</span> : null}
        </div>
        <span className="stat-note">{known && row.read_at !== null ? `${row.owner} · read ${readAt(row.read_at)}` : row.owner}</span>
      </div>
      {row.available === null ? null : (
        <Segmented
          label={`${row.name}: balance shown`}
          name={`balance-shown-${row.id}`}
          value={withLimit ? 'limit' : 'own'}
          options={[['own', 'Own money'], ['limit', 'With limit']]}
          onChange={(v) => setWithLimit(row.id, v === 'limit')}
        />
      )}
      <div className="acct-amount">
        {amount === null ? (
          <>
            <span className="acct-muted">No balance</span>
            <span className="stat-note">not in the total</span>
          </>
        ) : (
          <>
            <span className={isNegative(amount) ? 'num acct-over' : 'num'}>{balance(amount, row.currency)}</span>
            {withLimit && row.balance !== null ? (
              <span className="stat-note">{`Own money ${balance(row.balance, row.currency)}${hryvnia === null ? '' : `, ${hryvnia}`}`}</span>
            ) : hryvnia === null ? null : (
              <span className="stat-note">{hryvnia}</span>
            )}
          </>
        )}
      </div>
    </li>
  );
}

function InvestmentRow({ row }: { row: AccountRow }) {
  const inv = row.investment;
  return (
    <li data-testid="investment-account">
      <div className="acct-row acct-invest-row">
        <div className="acct-invest-head">
          <span className="acct-name acct-label">{row.name}</span>
          <span className="num acct-amount">{row.balance === null ? '—' : balance(row.balance, row.currency)}</span>
        </div>
        {inv && !isZero(inv.opening) ? <span className="stat-note">{plain(inv.opening)} added by hand</span> : null}
        {inv ? (
          <span className="stat-note">
            Put in {plain(inv.contributed)} · taken out {plain(inv.withdrawn)}
          </span>
        ) : null}
      </div>
      {inv && !isZero(inv.over_withdrawn) ? (
        <p role="status" className="panel panel-review acct-warning">
          <span>Taken out {uahExact(inv.over_withdrawn)} more than you put in.</span>{' '}
          <span>If a whole row is profit, mark it as Income on Transactions.</span>{' '}
          <span>Part of a row can't be marked yet.</span>
        </p>
      ) : null}
    </li>
  );
}

function Balances({ total, accounts, cash, debts }: { total: AccountsTotal; accounts: AccountRow[]; cash: AccountRow | null; debts: AccountRow[] }) {
  const banks = accounts.filter((a) => a.kind === 'bank');
  const sorted = [...debts].sort((a, b) => a.name.localeCompare(b.name));
  const investments = accounts.filter((a) => a.kind === 'investment').sort((a, b) => a.name.localeCompare(b.name));
  return (
    <>
      <TotalCard total={total} accounts={accounts} />
      <div className="acct-grid">
        <section className="panel panel-plain" aria-labelledby="acct-bank">
          <SectionHead id="acct-bank" title="Bank accounts" count={banks.length} sum={kindSum(total, 'bank')} />
          <ul className="acct-list">
            {banks.map((b) => (
              <BankRow key={b.id} row={b} />
            ))}
          </ul>
        </section>
        <div className="acct-side">
          <CashCard cash={cash} sum={kindSum(total, 'cash')} />
          {investments.length === 0 ? null : (
            <section className="panel panel-plain" aria-labelledby="acct-invest">
              <SectionHead id="acct-invest" title="Investments" sum={kindSum(total, 'investment')} />
              <p className="stat-note acct-section-note">Money put in minus money taken out, not market value</p>
              <ul className="acct-list">
                {investments.map((i) => (
                  <InvestmentRow key={i.id} row={i} />
                ))}
              </ul>
            </section>
          )}
          <section className="panel panel-plain" aria-labelledby="acct-debts">
            <SectionHead id="acct-debts" title="People who owe me" count={debts.length} sum={kindSum(total, 'debt')} />
            <ul className="acct-list">
              {sorted.map((d) => (
                <li key={d.id} className="acct-row" data-testid="debt-account">
                  <span className="acct-avatar" aria-hidden="true">
                    {d.name.charAt(0).toUpperCase()}
                  </span>
                  <span className="acct-name acct-label">{d.name}</span>
                  <span className={d.balance === null || isZero(d.balance) ? 'num acct-amount acct-muted' : 'num acct-amount'}>
                    {d.balance === null ? '—' : balance(d.balance, d.currency)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </>
  );
}

function TransferForm({ cash, debts, investments }: { cash: AccountRow | null; debts: AccountRow[]; investments: AccountRow[] }) {
  const refresh = useRefresh();
  const [kind, setKind] = useState<'person' | 'investment'>('person');
  // out: money leaves cash (lent, or put in)
  const [direction, setDirection] = useState<'out' | 'back'>('out');
  const [account, setAccount] = useState('');
  const [amount, setAmount] = useState('');
  const [date, setDate] = useState(today());
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const invest = kind === 'investment';
  const sorted = [...(invest ? investments : debts)].sort((a, b) => a.name.localeCompare(b.name));
  const mutation = useMutation({
    mutationFn: () => {
      const cashId = cash?.id ?? '';
      const [from, to] = direction === 'out' ? [cashId, account] : [account, cashId];
      return recordTransfer({ date, from_account: from, to_account: to, amount: typedAmount(amount), note: note.trim() === '' ? null : note.trim() });
    },
    onSuccess: async () => {
      setAmount('');
      setNote('');
      setError(null);
      await refresh();
    },
    onError: (e) => setError(errorText(e)),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    mutation.reset();
    if (!cash) return setError('No cash account yet');
    if (account === '') return setError(invest ? 'Choose an investment' : 'Choose a person');
    if (amount.trim() === '') return setError('Enter an amount');
    setError(null);
    mutation.mutate();
  };
  const changeKind = (next: 'person' | 'investment') => {
    setKind(next);
    setAccount('');
    setDirection('out');
    setError(null);
    mutation.reset();
  };
  const fieldLabel = invest ? 'Investment' : 'Person';
  return (
    <section className="panel panel-plain" aria-labelledby="acct-record">
      <div className="panel-head">
        <h2 id="acct-record">Record a transfer</h2>
      </div>
      <form className="acct-form" onSubmit={submit}>
        <div className="acct-segs">
          {investments.length === 0 ? null : (
            <Segmented label="Kind" name="transfer-kind" value={kind} options={[['person', 'Person'], ['investment', 'Investment']]} disabled={mutation.isPending} onChange={changeKind} />
          )}
          <Segmented
            label="Direction"
            name="transfer-direction"
            value={direction}
            options={[
              ['out', invest ? PUT_IN : LENT],
              ['back', invest ? TAKEN_OUT : PAID],
            ]}
            onChange={setDirection}
          />
        </div>
        <div className="acct-fields">
          <div className="field-box">
            <span className="stat-note">{fieldLabel}</span>
            <Select key={kind} label={fieldLabel} value={account} options={sorted.map((d) => ({ value: d.id, label: d.name }))} placeholder="Choose…" onChange={setAccount} />
          </div>
          <div className="field-box">
            <label className="stat-note" htmlFor="acct-amount">
              Amount {baseCurrency()}
            </label>
            <span className="acct-suffix">
              <input id="acct-amount" className="field num" type="text" inputMode="decimal" aria-invalid={mutation.isError && error !== null} value={amount} onChange={(e) => setAmount(e.target.value)} />
              <span className="field-suffix-unit" aria-hidden="true">
                {currencySign(baseCurrency())}
              </span>
            </span>
          </div>
          <label className="field-box">
            <span className="stat-note">Date</span>
            <input className="field" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </label>
          <label className="field-box acct-note">
            <span className="stat-note">Note</span>
            <input className="field" type="text" placeholder="optional note" value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
        </div>
        {error ? (
          <p role="alert" className="acct-error">
            {error}
          </p>
        ) : null}
        <button type="submit" className="btn btn-primary" disabled={mutation.isPending}>
          Record transfer
        </button>
      </form>
    </section>
  );
}

function Transfers({ rows, cash, investments }: { rows: TransferRow[]; cash: AccountRow | null; investments: AccountRow[] }) {
  const investmentIds = new Set(investments.map((a) => a.id));
  const refresh = useRefresh();
  const [undoing, setUndoing] = useState<TransferRow | null>(null);
  const sorted = [...rows].sort((a, b) => b.date.localeCompare(a.date) || b.created_at.localeCompare(a.created_at));
  return (
    <section className="panel panel-plain card-rows" aria-labelledby="acct-transfers">
      <div className="panel-head">
        <h2 id="acct-transfers">Transfers</h2>
      </div>
      {sorted.length === 0 ? (
        <p className="stat-note">No transfers yet</p>
      ) : (
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Direction</th>
                <th>Person or investment</th>
                <th className="num">Amount</th>
                <th>Note</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {sorted.map((r) => {
                const lent = r.from_account === cash?.id;
                const invest = investmentIds.has(lent ? r.to_account : r.from_account);
                const tone = invest ? (lent ? 'chip-mcc' : 'chip-ok') : lent ? 'chip-over' : 'chip-ok';
                const label = invest ? (lent ? PUT_IN : TAKEN_OUT) : lent ? LENT : PAID;
                return (
                  <tr key={r.id} data-testid="transfer-row">
                    <td className="col-date">{r.date}</td>
                    <td>
                      <span className={`chip ${tone}`}>{label}</span>
                    </td>
                    <td>{lent ? r.to_name : r.from_name}</td>
                    <td className="num">{uahExact(r.amount)}</td>
                    <td className={r.same_as_bank_row ? 'acct-bank-note' : undefined}>
                      {r.same_as_bank_row ? <span className="chip chip-over acct-bank-chip">Bank row too</span> : null}
                      {r.note ?? ''}
                      {r.same_as_bank_row ? (
                        <span className="stat-note acct-bank-text">The bank has the same amount on {r.same_as_bank_row}. If it is the same money, undo this transfer</span>
                      ) : null}
                    </td>
                    <td>
                      <button type="button" className="btn btn-ghost" onClick={() => setUndoing(r)}>
                        Undo
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {undoing ? (
        <UndoDialog title="Undo transfer" undo={() => undoTransfer(undoing.id)} refresh={refresh} onClose={() => setUndoing(null)}>
          {undoing.date}: {undoing.from_name} to {undoing.to_name}, <span className="num">{uahExact(undoing.amount)}</span>
        </UndoDialog>
      ) : null}
    </section>
  );
}

export function AccountsScreen() {
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: getAccounts });
  const transfers = useQuery({ queryKey: ['transfers'], queryFn: getTransfers });
  return (
    <div className="acct-page">
      <header className="headline page-head">
        <div>
          <h1>Accounts</h1>
          <p className="headline-sub">What I have and what people owe me</p>
        </div>
      </header>
      <BankLoad />
      <QueryState isPending={accounts.isPending} isError={accounts.isError} error={accounts.error} data={accounts.data} refetch={accounts.refetch} isEmpty={() => false}>
        {(screen) => {
          const cash = screen.accounts.find((r) => r.kind === 'cash') ?? null;
          const debts = screen.accounts.filter((r) => r.kind === 'debt');
          const investments = screen.accounts.filter((r) => r.kind === 'investment');
          return (
            <>
              <Balances total={screen.total} accounts={screen.accounts} cash={cash} debts={debts} />
              <TransferForm cash={cash} debts={debts} investments={investments} />
              <QueryState isPending={transfers.isPending} isError={transfers.isError} error={transfers.error} data={transfers.data} refetch={transfers.refetch} isEmpty={() => false}>
                {(rows) => <Transfers rows={rows} cash={cash} investments={investments} />}
              </QueryState>
            </>
          );
        }}
      </QueryState>
    </div>
  );
}
