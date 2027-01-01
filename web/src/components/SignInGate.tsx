import { useEffect, useId, useRef, type ReactNode } from 'react';
import { CardIcon } from '../shell/icons';
import { startSignIn, tryAgain, useSignIn } from '../signIn';
import { NoAccessLockIcon } from './Icons';

// Not document.activeElement: a Save button that is disabled while it saves has lost the focus by the time the dialog opens.
let lastFocus: EventTarget | null = null;
document.addEventListener('focusin', (e) => {
  if (!(e.target instanceof Element && e.target.closest('.signin-layer'))) lastFocus = e.target;
});

function SessionEnded({ lost, waiting, onSignedIn }: { lost: boolean; waiting: boolean; onSignedIn: () => void }) {
  const titleId = useId();
  const textId = useId();
  const button = useRef<HTMLButtonElement>(null);
  const opener = useRef(lastFocus);

  useEffect(() => {
    const from = opener.current;
    return () => {
      if (from instanceof HTMLElement && from.isConnected) from.focus();
    };
  }, []);
  useEffect(() => {
    button.current?.focus();
  }, [waiting]);
  // On window, capture: the dialog or popover underneath must not see Escape or Tab, or it closes and loses the typed text.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' && e.key !== 'Tab') return;
      e.preventDefault();
      e.stopPropagation();
      button.current?.focus();
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, []);

  return (
    // mousedown stops here: an open popover closes on a press outside it
    <div className="signin-layer" onMouseDown={(e) => { e.preventDefault(); e.stopPropagation(); }}>
      <div className="signin-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={textId}>
        <h2 id={titleId} className="signin-title">{waiting ? 'Waiting for the sign-in' : 'Your session ended'}</h2>
        <div id={textId}>
          <p className="signin-line">{waiting ? 'Finish it in the new tab.' : 'Sign in with Google to go on.'}</p>
          <p className="signin-line">{waiting ? 'This page goes on by itself.' : 'What you typed on this page is still here.'}</p>
        </div>
        {lost ? (
          <div className="signin-warning" role="alert">
            <p>Your last change was not saved.</p>
            <p>Save it again after you sign in.</p>
          </div>
        ) : null}
        <div className="signin-actions">
          <button ref={button} type="button" className={waiting ? 'btn btn-secondary' : 'btn btn-primary'} onClick={() => startSignIn(onSignedIn)}>
            {waiting ? 'Open the tab again' : 'Sign in'}
          </button>
        </div>
      </div>
    </div>
  );
}

const useAnotherAccount = () => location.assign('/?gcp-iap-mode=CLEAR_LOGIN_COOKIE');

function WaitingRole({ email, onSignedIn }: { email: string; onSignedIn: () => void }) {
  return (
    <div className="signin-page">
      <div className="signin-card">
        <span className="signin-lock">
          <CardIcon name="left" size={24} />
        </span>
        <h1 className="signin-title">You don't have a role yet</h1>
        <div>
          <p className="signin-line">You signed in as {email}.</p>
          <p className="signin-line">An owner of MoneyFlow has to give you a role.</p>
          <p className="signin-line">After that, press Try again.</p>
        </div>
        <div className="signin-choices">
          <button type="button" className="btn btn-secondary" onClick={useAnotherAccount}>
            Use another account
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void tryAgain(onSignedIn)}>
            Try again
          </button>
        </div>
      </div>
    </div>
  );
}

function NoAccess() {
  return (
    <div className="signin-page">
      <div className="signin-card">
        <span className="signin-lock">
          <NoAccessLockIcon size={24} />
        </span>
        <h1 className="signin-title">This account has no access</h1>
        <div>
          <p className="signin-line">This Google account can't open MoneyFlow.</p>
          <p className="signin-line">If you need access, ask an owner.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={useAnotherAccount}>
          Use another account
        </button>
      </div>
    </div>
  );
}

export function SignInGate({ children, onSignedIn = () => undefined }: { children: ReactNode; onSignedIn?: () => void }) {
  const state = useSignIn();
  if (state.kind === 'no-access') return <NoAccess />;
  if (state.kind === 'waiting-role') return <WaitingRole email={state.email} onSignedIn={onSignedIn} />;
  return (
    <>
      {children}
      {state.kind === 'ended' ? <SessionEnded lost={state.lost} waiting={state.waiting} onSignedIn={onSignedIn} /> : null}
    </>
  );
}
