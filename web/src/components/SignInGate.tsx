import { useEffect, useId, useRef, type ReactNode } from 'react';
import { useTexts } from '../i18n';
import { CardIcon } from '../shell/icons';
import { startSignIn, tryAgain, useSignIn } from '../signIn';
import { NoAccessLockIcon } from './Icons';

// Not document.activeElement: a Save button that is disabled while it saves has lost the focus by the time the dialog opens.
let lastFocus: EventTarget | null = null;
document.addEventListener('focusin', (e) => {
  if (!(e.target instanceof Element && e.target.closest('.signin-layer'))) lastFocus = e.target;
});

function SessionEnded({ lost, waiting, onSignedIn }: { lost: boolean; waiting: boolean; onSignedIn: () => void }) {
  const t = useTexts();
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
        <h2 id={titleId} className="signin-title">{waiting ? t.signIn.waitingTitle : t.signIn.endedTitle}</h2>
        <div id={textId}>
          <p className="signin-line">{waiting ? t.signIn.finishInTab : t.signIn.signInToGoOn}</p>
          <p className="signin-line">{waiting ? t.signIn.goesOnByItself : t.signIn.stillHere}</p>
        </div>
        {lost ? (
          <div className="signin-warning" role="alert">
            <p>{t.signIn.notSaved}</p>
            <p>{t.signIn.saveAgain}</p>
          </div>
        ) : null}
        <div className="signin-actions">
          <button ref={button} type="button" className={waiting ? 'btn btn-secondary' : 'btn btn-primary'} onClick={() => startSignIn(onSignedIn)}>
            {waiting ? t.signIn.openTabAgain : t.signIn.signIn}
          </button>
        </div>
      </div>
    </div>
  );
}

const useAnotherAccount = () => location.assign('/?gcp-iap-mode=CLEAR_LOGIN_COOKIE');

function WaitingRole({ email, onSignedIn }: { email: string; onSignedIn: () => void }) {
  const t = useTexts();
  return (
    <div className="signin-page">
      <div className="signin-card">
        <span className="signin-lock">
          <CardIcon name="left" size={24} />
        </span>
        <h1 className="signin-title">{t.signIn.noRoleTitle}</h1>
        <div>
          <p className="signin-line">{t.signIn.signedInAs(email)}</p>
          <p className="signin-line">{t.signIn.ownerGivesRole}</p>
          <p className="signin-line">{t.signIn.thenTryAgain}</p>
        </div>
        <div className="signin-choices">
          <button type="button" className="btn btn-secondary" onClick={useAnotherAccount}>
            {t.signIn.useAnotherAccount}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void tryAgain(onSignedIn)}>
            {t.signIn.tryAgain}
          </button>
        </div>
      </div>
    </div>
  );
}

function NoAccess() {
  const t = useTexts();
  return (
    <div className="signin-page">
      <div className="signin-card">
        <span className="signin-lock">
          <NoAccessLockIcon size={24} />
        </span>
        <h1 className="signin-title">{t.signIn.noAccessTitle}</h1>
        <div>
          <p className="signin-line">{t.signIn.noAccess}</p>
          <p className="signin-line">{t.signIn.askOwner}</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={useAnotherAccount}>
          {t.signIn.useAnotherAccount}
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
