import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useId, useState } from 'react';
import {
  getMeta,
  getSalary,
  previewSalaryMonth,
  previewSalaryRemoval,
  putSalaryMonth,
  refusedText,
  removeSalaryMonth,
  type SalaryEffect,
} from '../api';
import { Modal } from '../components/Modal';
import { Select } from '../components/Select';
import { Toast } from '../components/Toast';
import { balance, dayMonth } from '../format';
import { texts, useTexts } from '../i18n';
import { CardIcon } from '../shell/icons';
import { effectLines, monthYear, removalLines, savedText } from './salaryText';
import { makeStale } from '../makeStale';

export type SalarySaved = { id: string; message: string; previous: { month: string; start: string } | null };

export type SalaryMonthFormProps = {
  id: string;
  canRemove: boolean;
  onClose: () => void;
  onSaved: (saved: SalarySaved) => void;
  titleId?: string; // names the dialog around the form
  onPending?: (pending: boolean) => void; // a write is on its way: the dialog must stay
};

const reason = (e: unknown): string => (e instanceof Error ? e.message : texts().salary.saveFailed);

// a preview is never read from cache: any write changes it
const FRESH = { gcTime: 0, retry: false } as const;

function EffectBox({ lines, error }: { lines: string[] | null; error: Error | null }) {
  const t = useTexts();
  if (error) {
    return <div className="salary-effect plan-editor-error" role="alert">{error.message}</div>;
  }
  return (
    <div className="salary-effect">
      {lines ? lines.map((line) => <p key={line}>{line}</p>) : <span className="plan-editor-note">{t.salary.counting}</span>}
    </div>
  );
}

export function SalaryMonthForm({ id, canRemove, onClose, onSaved, titleId, onPending }: SalaryMonthFormProps) {
  const t = useTexts();
  const client = useQueryClient();
  const [picked, setPicked] = useState<string | undefined>();
  const [start, setStart] = useState<string | undefined>();
  const [removing, setRemoving] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const read = useQuery({ queryKey: ['salary', id], queryFn: () => getSalary(id), retry: false });
  const salary = read.data;
  const month = picked ?? salary?.month ?? salary?.suggested_month;
  const preview = useQuery({
    queryKey: ['salary', id, 'preview', month, start],
    queryFn: () => previewSalaryMonth(id, month as string, start),
    enabled: month !== undefined,
    ...FRESH,
  });
  const removal = useQuery({
    queryKey: ['salary', id, 'removal'],
    queryFn: () => previewSalaryRemoval(id),
    enabled: removing,
    ...FRESH,
  });
  const effect = preview.isError ? undefined : preview.data;

  async function write(call: () => Promise<SalaryEffect>) {
    if (!salary) return;
    setPending(true);
    onPending?.(true);
    setError(null);
    try {
      const answer = await call();
      const previous = salary.month && salary.start ? { month: salary.month, start: salary.start } : null;
      onSaved({ id, message: savedText(answer), previous });
      void makeStale(client);
    } catch (e) {
      setError(reason(e));
    } finally {
      setPending(false);
      onPending?.(false);
    }
  }

  const back = () => {
    setError(null);
    setRemoving(false);
  };
  const cancel = (
    // autoFocus: the button that switched the view is gone, so focus would leave the dialog
    <button key={removing ? 'back' : 'cancel'} type="button" className="btn btn-ghost" autoFocus disabled={pending} onClick={removing ? back : onClose}>
      {t.common.cancel}
    </button>
  );
  const title = (
    <h2 id={titleId} className="modal-title">
      {removing ? t.salary.removeTitle : t.salary.whichMonth}
    </h2>
  );

  if (!salary || month === undefined) {
    return (
      <>
        {title}
        {read.isError ? <span className="plan-editor-note plan-editor-error" role="alert">{read.error.message}</span> : null}
        <div key="actions" className="modal-actions">{cancel}</div>
      </>
    );
  }

  const own = salary.date;
  const on = start ?? effect?.start;
  const starts = [...new Set([own, month + '-01', ...(month === salary.month && salary.start ? [salary.start] : [])])];
  const stored = month === salary.month && effect?.start === salary.start;
  const about = (
    <p className="salary-about">
      {t.salary.about(salary.description, balance(salary.amount, salary.currency), dayMonth(own))}
    </p>
  );
  const errorLine = error ? <span className="plan-editor-note plan-editor-error" role="alert">{error}</span> : null;

  if (removing) {
    return (
      <>
        {title}
        {about}
        <EffectBox lines={removal.data ? removalLines(salary, removal.data) : null} error={removal.error} />
        {errorLine}
        <div key="actions" className="modal-actions">
          {cancel}
          <button
            type="button"
            className="btn btn-primary"
            disabled={!removal.data || removal.isError || pending}
            onClick={() => void write(() => removeSalaryMonth(id))}
          >
            {t.salary.remove}
          </button>
        </div>
      </>
    );
  }

  return (
    <>
      {title}
      {about}
      <div className="field-box">
        <span className="field-label" aria-hidden="true">{t.common.month}</span>
        <Select
          label={t.common.month}
          value={month}
          disabled={pending}
          options={salary.months.map((m) => ({ value: m, label: monthYear(m) }))}
          onChange={(m) => {
            setError(null);
            setPicked(m);
            setStart(undefined);
          }}
        />
      </div>
      <div className="field-box">
        <span className="field-label">{t.salary.countsFrom}</span>
        <div className="segmented salary-starts" role="group" aria-label={t.salary.countsFrom}>
          {starts.map((day) => (
            <button
              key={day}
              type="button"
              aria-pressed={on === day}
              disabled={pending}
              onClick={() => {
                setError(null);
                setStart(day);
              }}
            >
              {day === own ? t.salary.dayItCame(dayMonth(day)) : dayMonth(day)}
            </button>
          ))}
        </div>
      </div>
      <EffectBox lines={effect ? effectLines(salary, effect) : null} error={preview.error} />
      {errorLine}
      <div key="actions" className="modal-actions">
        {canRemove && salary.month ? (
          <button
            type="button"
            className="btn btn-text salary-remove"
            disabled={pending}
            onClick={() => {
              setError(null);
              setRemoving(true);
            }}
          >
            {t.salary.removeMonth}
          </button>
        ) : null}
        {cancel}
        <button
          type="button"
          className="btn btn-primary"
          disabled={!effect?.start || stored || pending}
          onClick={() => void write(() => putSalaryMonth(id, { month, start: effect?.start as string }))}
        >
          {t.common.save}
        </button>
      </div>
    </>
  );
}

// The toast after a save or a removal. Undo puts back the answer that was there before, or removes it.
export function SalaryToast({ saved, onDismiss }: { saved: SalarySaved; onDismiss: () => void }) {
  const t = useTexts();
  const client = useQueryClient();
  const [message, setMessage] = useState(saved.message);
  const [busy, setBusy] = useState(false);
  async function undo() {
    setBusy(true);
    try {
      await (saved.previous ? putSalaryMonth(saved.id, saved.previous) : removeSalaryMonth(saved.id));
      onDismiss();
      void makeStale(client);
    } catch (e) {
      setMessage(refusedText(e, texts().salary.undoFailed(reason(e))));
      setBusy(false);
    }
  }
  return <Toast message={message} actionLabel={t.salary.undo} busy={busy} onAction={() => void undo()} onDismiss={onDismiss} />;
}

// This cycle: one card for each waiting salary.
export function SalaryCards({ onChoose }: { onChoose: (id: string) => void }) {
  const t = useTexts();
  // the shell reads meta already: a card that appears asks for nothing again
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta, refetchOnMount: false, retryOnMount: false });
  return (
    <>
      {(meta.data?.waiting_salaries ?? []).map((s) => (
        <section key={s.transaction_id} className="panel panel-review salary-card">
          <CardIcon name="alert" size={18} />
          <div className="salary-card-text">
            <h2>{t.salary.whichMonth}</h2>
            <p>
              {s.description} · {balance(s.amount, s.currency)} · {dayMonth(s.date)}
            </p>
          </div>
          <p className="salary-card-note">{t.salary.notInMonth}</p>
          <button type="button" className="btn btn-primary" onClick={() => onChoose(s.transaction_id)}>
            {t.salary.chooseMonth}
          </button>
        </section>
      ))}
    </>
  );
}

// The dialog of a card and the toast after it. It stays mounted while the cards come and go with the cycle.
export function SalaryAnswer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const titleId = useId();
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState<(SalarySaved & { n: number }) | null>(null);
  const dismiss = useCallback(() => setSaved(null), []);
  return (
    <>
      {id !== null ? (
        <Modal className="modal plan-editor salary-dialog" labelledBy={titleId} busy={pending} onClose={onClose}>
          <SalaryMonthForm
            id={id}
            canRemove={false}
            titleId={titleId}
            onPending={setPending}
            onClose={onClose}
            onSaved={(s) => {
              onClose();
              setSaved((old) => ({ ...s, n: (old?.n ?? 0) + 1 }));
            }}
          />
        </Modal>
      ) : null}
      {saved ? <SalaryToast key={saved.n} saved={saved} onDismiss={dismiss} /> : null}
    </>
  );
}
