import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react';
import { putPlanClosed, refusedText, type PlanClosed, type State } from '../api';
import { Toast } from '../components/Toast';
import { texts } from '../i18n';
import { makeStale } from '../makeStale';

export type LineKind = 'unplanned' | 'over' | 'closed' | 'paid' | 'open';

// A line under two units short of its plan reads as paid (MF-14): kopecks left over are not money still to pay.
// A category carries no closed mark: it reads closed when nothing is left but its plan was not spent.
export function lineKind(l: { plan: string; spent: string; left: string; state: State; closed?: boolean }): LineKind {
  if (l.state === 'unplanned') return 'unplanned';
  if (l.state === 'over') return 'over';
  const unspent = Math.round(Number(l.plan) * 100) - Math.round(Number(l.spent) * 100);
  if (l.closed || (Number(l.left) < 2 && unspent >= 200)) return 'closed';
  if (Number(l.plan) > 0 && Number(l.spent) > 0 && Number(l.left) >= 0 && Number(l.left) < 2) return 'paid';
  return 'open';
}

type Mark = { body: PlanClosed; announce: boolean };
type Notice = { n: number; message: string; actionLabel: string; mark: Mark };

type CloseLine = { send: (mark: Mark) => Promise<void> };

const Context = createContext<CloseLine | null>(null);

// null outside the provider: there is nothing to write with, so no buttons are drawn.
export const useCloseLine = () => useContext(Context);

export function CloseLineProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false); // a ref: it also holds a second click made before the next render
  const count = useRef(0);
  const dismiss = useCallback(() => setNotice(null), []);

  const send = async (mark: Mark) => {
    if (running.current) return;
    const show = (message: string, actionLabel: string, next: Mark) => setNotice({ n: ++count.current, message, actionLabel, mark: next });
    // held only until the write is answered: the reload is slow, and a click on another line must not be dropped
    running.current = true;
    setBusy(true);
    try {
      await putPlanClosed(mark.body);
    } catch (e) {
      const { cycle } = texts();
      show(refusedText(e, mark.body.closed ? cycle.closeFailed : cycle.undoFailed), cycle.retry, mark);
      return;
    } finally {
      running.current = false;
      setBusy(false);
    }
    const { category, subcategory, closed } = mark.body;
    if (closed && mark.announce) {
      const name = subcategory ? category + ' · ' + subcategory : category;
      const { cycle } = texts();
      show(cycle.isClosed(name), cycle.undo, { body: { ...mark.body, closed: false }, announce: false });
    } else setNotice(null);
    await Promise.all(['cycle', 'plan', 'months'].map((k) => makeStale(queryClient, { queryKey: [k] })));
  };

  return (
    <Context.Provider value={{ send }}>
      {children}
      {notice ? (
        <Toast key={notice.n} message={notice.message} actionLabel={notice.actionLabel} busy={busy} onAction={() => void send(notice.mark)} onDismiss={dismiss} />
      ) : null}
    </Context.Provider>
  );
}
