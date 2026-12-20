import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, getAccounts, getTransfers, recordTransfer, undoTransfer } from '../api';
import type { AccountOut, TransferRow } from '../api';
import { uahExact } from '../format';
import { QueryState } from '../QueryState';
import { getWriteToken } from '../writeToken';

const INVALIDATE = ['accounts', 'transfers', 'cycle', 'months', 'transactions'];
const LENT = 'Lent in cash';
const PAID = 'Paid back in cash';

const errorText = (e: unknown): string => (e instanceof ApiError ? e.detail : e instanceof Error ? e.message : String(e));

const today = (): string => {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};

function useRefresh() {
  const queryClient = useQueryClient();
  return () => Promise.all(INVALIDATE.map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
}

function Balances({ cash, debts }: { cash: AccountOut | null; debts: AccountOut[] }) {
  const sorted = [...debts].sort((a, b) => a.name.localeCompare(b.name));
  const total = debts.reduce((sum, d) => sum + Math.round(Number(d.balance) * 100), 0);
  return (
    <div className="acct-balances">
      <section className="panel panel-plain" aria-labelledby="acct-cash">
        <div className="panel-head">
          <h2 id="acct-cash">Cash in hand</h2>
        </div>
        <p className="acct-cash-name">{cash?.name ?? '—'}</p>
        <p className="num acct-big">{cash ? uahExact(cash.balance) : '—'}</p>
      </section>
      <section className="panel panel-plain" aria-labelledby="acct-debts">
        <div className="panel-head">
          <h2 id="acct-debts">People who owe me</h2>
          <span className="chip chip-count">{debts.length}</span>
          <span className="num panel-head-end">{uahExact((total / 100).toFixed(2))}</span>
        </div>
        <ul className="acct-list">
          {sorted.map((d) => (
            <li key={d.id} className="acct-row" data-testid="debt-account">
              <span className="acct-avatar" aria-hidden="true">
                {d.name.charAt(0).toUpperCase()}
              </span>
              <span className="acct-name">{d.name}</span>
              <span className="num">{uahExact(d.balance)}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function TransferForm({ cash, debts, token }: { cash: AccountOut | null; debts: AccountOut[]; token: string }) {
  const refresh = useRefresh();
  const [direction, setDirection] = useState<'lent' | 'paid'>('lent');
  const [person, setPerson] = useState('');
  const [amount, setAmount] = useState('');
  const [date, setDate] = useState(today());
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const sorted = [...debts].sort((a, b) => a.name.localeCompare(b.name));
  const mutation = useMutation({
    mutationFn: () => {
      const cashId = cash?.id ?? '';
      const [from, to] = direction === 'lent' ? [cashId, person] : [person, cashId];
      return recordTransfer({ date, from_account: from, to_account: to, amount: amount.trim().replace(',', '.'), note: note.trim() === '' ? null : note.trim() }, token);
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
    if (!cash) return setError('No cash account yet');
    if (person === '') return setError('Choose a person');
    if (amount.trim() === '') return setError('Enter an amount');
    setError(null);
    mutation.mutate();
  };
  return (
    <section className="panel panel-plain" aria-labelledby="acct-record">
      <div className="panel-head">
        <h2 id="acct-record">Record a transfer</h2>
      </div>
      <form className="acct-form" onSubmit={submit}>
        <div className="acct-seg" role="radiogroup" aria-label="Direction">
          <label>
            <input type="radio" name="direction" checked={direction === 'lent'} onChange={() => setDirection('lent')} />
            <span>{LENT}</span>
          </label>
          <label>
            <input type="radio" name="direction" checked={direction === 'paid'} onChange={() => setDirection('paid')} />
            <span>{PAID}</span>
          </label>
        </div>
        <div className="acct-fields">
          <label className="field-box">
            <span className="stat-note">Person</span>
            <select className="field" value={person} onChange={(e) => setPerson(e.target.value)}>
              <option value="">Choose…</option>
              {sorted.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          <div className="field-box">
            <label className="stat-note" htmlFor="acct-amount">
              Amount UAH
            </label>
            <input id="acct-amount" className="field num" type="text" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
            {error ? (
              <p role="alert" className="acct-error">
                {error}
              </p>
            ) : null}
          </div>
          <label className="field-box">
            <span className="stat-note">Date</span>
            <input className="field" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </label>
          <label className="field-box acct-note">
            <span className="stat-note">Note</span>
            <input className="field" type="text" value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
        </div>
        <button type="submit" className="btn btn-primary" disabled={mutation.isPending}>
          Record transfer
        </button>
      </form>
    </section>
  );
}

function UndoDialog({ row, token, onClose }: { row: TransferRow; token: string; onClose: () => void }) {
  const refresh = useRefresh();
  const dialogRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => undoTransfer(row.id, token),
    onSuccess: async () => {
      onClose();
      await refresh();
    },
    onError: (e) => setError(errorText(e)),
  });
  useEffect(() => {
    dialogRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div ref={dialogRef} className="modal" role="dialog" aria-modal="true" aria-labelledby="acct-undo-title" tabIndex={-1} onClick={(e) => e.stopPropagation()}>
        <h2 id="acct-undo-title" className="modal-title">
          Undo transfer
        </h2>
        <p className="stat-note">
          {row.date}: {row.from_name} to {row.to_name}, <span className="num">{uahExact(row.amount)}</span>
        </p>
        {error ? (
          <p role="alert" className="acct-error">
            {error}
          </p>
        ) : null}
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" disabled={mutation.isPending} onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn btn-primary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
            Undo
          </button>
        </div>
      </div>
    </div>
  );
}

function Transfers({ rows, cash, token }: { rows: TransferRow[]; cash: AccountOut | null; token: string | null }) {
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
                <th>Person</th>
                <th className="num">Amount</th>
                <th>Note</th>
                {token ? <th aria-label="Actions" /> : null}
              </tr>
            </thead>
            <tbody>
              {sorted.map((r) => {
                const lent = r.from_account === cash?.id;
                return (
                  <tr key={r.id} data-testid="transfer-row">
                    <td className="col-date">{r.date}</td>
                    <td>
                      <span className={lent ? 'chip chip-over' : 'chip chip-ok'}>{lent ? LENT : PAID}</span>
                    </td>
                    <td>{lent ? r.to_name : r.from_name}</td>
                    <td className="num">{uahExact(r.amount)}</td>
                    <td>{r.note ?? ''}</td>
                    {token ? (
                      <td>
                        <button type="button" className="btn btn-ghost" onClick={() => setUndoing(r)}>
                          Undo
                        </button>
                      </td>
                    ) : null}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {undoing && token ? <UndoDialog row={undoing} token={token} onClose={() => setUndoing(null)} /> : null}
    </section>
  );
}

export function AccountsScreen() {
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: getAccounts });
  const transfers = useQuery({ queryKey: ['transfers'], queryFn: getTransfers });
  const token = getWriteToken();
  return (
    <div className="acct-page">
      <header className="headline page-head">
        <div>
          <h1>Accounts</h1>
          <p className="headline-sub">Cash in hand and what people owe me</p>
        </div>
      </header>
      <QueryState isPending={accounts.isPending} isError={accounts.isError} error={accounts.error} data={accounts.data} refetch={accounts.refetch} isEmpty={() => false}>
        {(a) => (
          <>
            <Balances cash={a.cash} debts={a.debts} />
            {token ? <TransferForm cash={a.cash} debts={a.debts} token={token} /> : null}
            <QueryState isPending={transfers.isPending} isError={transfers.isError} error={transfers.error} data={transfers.data} refetch={transfers.refetch} isEmpty={() => false}>
              {(rows) => <Transfers rows={rows} cash={a.cash} token={token} />}
            </QueryState>
          </>
        )}
      </QueryState>
    </div>
  );
}
