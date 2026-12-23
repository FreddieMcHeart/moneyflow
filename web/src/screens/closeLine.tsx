import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react';
import { ApiError, putPlanClosed, type PlanClosed, type State } from '../api';
import { Toast } from '../components/Toast';
import { getWriteToken } from '../writeToken';
import { TokenField, useWriteTokenState } from './Plan';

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

export type Place = 'coming' | 'plan';
type Mark = { body: PlanClosed; place: Place; announce: boolean };
type Notice = { n: number; message: string; actionLabel: string; mark: Mark };

type CloseLine = {
  send: (mark: Mark, after?: () => void) => Promise<void>;
  prompt: Place | null;
  tokenState: ReturnType<typeof useWriteTokenState>;
};

const Context = createContext<CloseLine | null>(null);

// null outside the provider: there is nothing to write with, so no buttons are drawn.
export const useCloseLine = () => useContext(Context);

export function CloseLineProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const tokenState = useWriteTokenState();
  const [prompt, setPrompt] = useState<Place | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false); // a ref: it also holds a second click made before the next render
  const count = useRef(0);
  const dismiss = useCallback(() => setNotice(null), []);

  const send = async (mark: Mark, after?: () => void) => {
    if (running.current) return;
    const askForToken = () => {
      tokenState.drop();
      setPrompt(mark.place);
      setNotice(null);
    };
    const token = getWriteToken();
    if (!token) return askForToken();
    const show = (message: string, actionLabel: string, next: Mark) => setNotice({ n: ++count.current, message, actionLabel, mark: next });
    running.current = true;
    setBusy(true);
    try {
      await putPlanClosed(mark.body, token);
      const { category, subcategory, closed } = mark.body;
      if (closed && mark.announce) {
        const name = subcategory ? category + ' · ' + subcategory : category;
        show(name + ' is closed', 'Undo', { body: { ...mark.body, closed: false }, place: mark.place, announce: false });
      } else setNotice(null);
      await Promise.all(['cycle', 'plan', 'months'].map((k) => queryClient.invalidateQueries({ queryKey: [k] })));
      after?.();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) askForToken();
      else show((mark.body.closed ? 'Close' : 'Undo') + ' failed, try again', 'Retry', mark);
    } finally {
      running.current = false;
      setBusy(false);
    }
  };

  return (
    <Context.Provider value={{ send, prompt, tokenState }}>
      {children}
      {notice ? (
        <Toast key={notice.n} message={notice.message} actionLabel={notice.actionLabel} busy={busy} onAction={() => void send(notice.mark)} onDismiss={dismiss} />
      ) : null}
    </Context.Provider>
  );
}

export function CloseTokenPrompt({ place }: { place: Place }) {
  const close = useCloseLine();
  if (!close || close.prompt !== place || close.tokenState.token) return null;
  return <TokenField state={close.tokenState} />;
}
