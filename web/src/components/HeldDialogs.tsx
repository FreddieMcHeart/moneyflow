import { useQuery } from '@tanstack/react-query';
import { useId, useState, type ReactNode } from 'react';
import { ApiError, getCategories, leaveHeldOut, refusedText, settleAsSpending, type BankLoad } from '../api';
import { balance } from '../format';
import { texts, useTexts } from '../i18n';
import { heldReason } from './heldReason';
import { Modal } from './Modal';
import { CategoryFields, ReasonField } from './TxFields';

export type HeldRow = BankLoad['held'][number];
export type HeldKind = 'spending' | 'not-counted';

interface Answers {
  onClose: () => void;
  onSaved: (load: BankLoad, said: string) => void;
  onRefused: (said: string) => void; // nothing left to do in the window
  onFailed: () => void; // the window stays; the answer may be lost, so the state is read again
}
type Props = Answers & { row: HeldRow };

const sum = (row: HeldRow): string => balance(row.amount, row.currency);

export function endingWords(e: unknown): string | null {
  if (!(e instanceof ApiError)) return null;
  if (e.status === 404) return texts().held.notWaiting;
  // eslint-disable-next-line no-restricted-syntax -- the server's own words, compared and never shown
  if (e.status === 409 && e.detail === 'a load is going') return texts().held.loadGoing;
  return null;
}

function stayingWords(e: unknown): string {
  if (e instanceof ApiError && e.status === 422) return texts().held.notSavedBecause(heldReason(e.detail));
  return refusedText(e, texts().held.couldNotSave);
}

function HeldWindow({ title, row, ready, send, said, onClose, onSaved, onRefused, onFailed, children }: Props & {
  title: string;
  ready: boolean;
  send: () => Promise<BankLoad>;
  said: string;
  children: ReactNode;
}) {
  const t = useTexts();
  const titleId = useId();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function failed(e: unknown) {
    const ending = endingWords(e);
    if (ending) return onRefused(ending);
    setError(stayingWords(e));
    setPending(false);
    onFailed();
  }

  async function save() {
    if (!ready || pending) return;
    setPending(true);
    setError(null);
    try {
      onSaved(await send(), said);
    } catch (e) {
      failed(e);
    }
  }

  return (
    <Modal className="modal plan-editor tx-editor" labelledBy={titleId} busy={pending} onClose={onClose}>
      <h2 id={titleId} className="modal-title">{title}</h2>
      <form
        className="tx-mark"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <p className="stat-note">
          {`${row.description} · ${balance(`-${row.amount}`, row.currency)} · ${row.day}`}
          {row.comment ? (
            <>
              <br />
              {t.common.quoted(row.comment)}
            </>
          ) : null}
        </p>
        {children}
        {error ? (
          <span className="plan-editor-note plan-editor-error" role="alert">{error}</span>
        ) : null}
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" disabled={pending} onClick={onClose}>
            {t.common.cancel}
          </button>
          <button type="submit" className="btn btn-primary" disabled={!ready || pending}>
            {t.common.save}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function SpendingWindow(props: Props) {
  const t = useTexts();
  const entries = useQuery({ queryKey: ['categories'], queryFn: getCategories }).data?.categories ?? [];
  const [chosen, setCategory] = useState('');
  const [chosenSub, setSub] = useState('');
  // a name can be removed on another device while the window is open
  const entry = entries.find((c) => c.category === chosen);
  const category = entry?.category ?? '';
  const sub = entry?.subcategories.includes(chosenSub) ? chosenSub : '';
  return (
    <HeldWindow
      {...props}
      title={t.held.spending}
      ready={category !== ''}
      send={() => settleAsSpending(props.row.id, { category, subcategory: sub || null })}
      said={t.held.savedSpending(sum(props.row), category, sub)}
    >
      <CategoryFields
        entries={entries}
        category={category}
        sub={sub}
        onCategory={(v) => {
          setCategory(v);
          setSub('');
        }}
        onSub={setSub}
      />
    </HeldWindow>
  );
}

function NotCountedWindow(props: Props) {
  const t = useTexts();
  const [reason, setReason] = useState('');
  const note = reason.trim();
  return (
    <HeldWindow
      {...props}
      title={t.held.notCountedTitle}
      ready={note !== ''}
      send={() => leaveHeldOut(props.row.id, note)}
      said={t.held.savedNotCounted(sum(props.row))}
    >
      <ReasonField value={reason} onChange={setReason} />
      <p className="plan-editor-note">{t.held.staysOut}</p>
    </HeldWindow>
  );
}

export function HeldDialog({ kind, ...props }: Props & { kind: HeldKind }) {
  return kind === 'spending' ? <SpendingWindow {...props} /> : <NotCountedWindow {...props} />;
}
