import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { ApiError, setRole, type Person, type Role } from '../api';
import { Modal } from '../components/Modal';
import { RadioSegmented } from '../components/RadioSegmented';
import { Toast } from '../components/Toast';
import { QueryState } from '../QueryState';
import { usePeople } from '../usePeople';

const GROUPS: { title: string; has: (p: Person) => boolean; review?: boolean }[] = [
  { title: 'Waiting for a role', has: (p) => p.listed && p.role === 'waiting', review: true },
  { title: 'Have access', has: (p) => p.listed && (p.role === 'owner' || p.role === 'editor') },
  { title: 'No access', has: (p) => !p.listed || p.role === 'closed' },
];

type Choice = Exclude<Role, 'waiting'>;
const ROLES = [['owner', 'Owner'], ['editor', 'Editor'], ['closed', 'Closed']] as const;

function note(p: Person, onlyOwner: boolean): string {
  if (!p.listed) return "Can't sign in any more. The role counts again if the address comes back.";
  if (onlyOwner) return 'The only owner. To change this, make someone else an owner first.';
  if (p.role === 'owner') return 'Sees and changes everything, and this page';
  if (p.role === 'editor') return 'Sees and changes everything except this page';
  if (p.role === 'closed') return "Can't see any data";
  return 'Signs in, but sees no data. Choose a role.';
}

/** The question a choice asks before it is saved, if it asks one. */
function question(p: Person, role: Choice): { title: string; lines: [string, string]; ok: string } | null {
  const back = 'Another owner can give you the role back.';
  if (role === 'closed') {
    return {
      title: 'Close access?',
      lines: p.you ? ["You won't see any data any more.", back] : [p.email + " won't see any data any more.", 'You can choose a role here again later.'],
      ok: 'Close access',
    };
  }
  if (p.you && p.role === 'owner' && role === 'editor') {
    return { title: 'Stop being an owner?', lines: ["You won't see this page any more.", back], ok: 'Make me an editor' };
  }
  return null;
}

function refusal(e: Error): string {
  if (!(e instanceof ApiError) || e.status !== 409) return 'Not saved. Try again.';
  return 'Not saved. ' + e.detail.charAt(0).toUpperCase() + e.detail.slice(1) + '.';
}

export function PeopleScreen() {
  const client = useQueryClient();
  const titleId = useId();
  const people = usePeople(true);
  const [asked, setAsked] = useState<{ person: Person; role: Choice } | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const dismiss = useCallback(() => setFailed(null), []);
  const page = useRef<HTMLDivElement>(null);
  const saved = useRef<string | null>(null);
  const save = useMutation({
    mutationFn: ({ person, role }: { person: Person; role: Choice }) => setRole(person.email, role),
    onMutate: ({ person }) => {
      dismiss();
      saved.current = person.email;
    },
    onError: (e) => setFailed(refusal(e)),
    // also after a failure: the save may have been applied, or someone else changed the list
    onSettled: () =>
      Promise.all([client.invalidateQueries({ queryKey: ['people'] }), client.invalidateQueries({ queryKey: ['meta'] })]),
  });

  // A person who moved to another group has a new row, so the focus fell to the body.
  useEffect(() => {
    if (save.isPending || !saved.current) return;
    if (document.activeElement === document.body) {
      const group = [...(page.current?.querySelectorAll('[role="radiogroup"]') ?? [])].find((g) => g.getAttribute('aria-label') === saved.current);
      group?.querySelector<HTMLElement>('[tabindex="0"]')?.focus();
    }
    saved.current = null;
  }, [save.isPending]);

  function choose(person: Person, role: Choice) {
    if (role === person.role) return;
    if (question(person, role)) setAsked({ person, role });
    else save.mutate({ person, role });
  }

  const ask = asked && question(asked.person, asked.role);
  return (
    <div ref={page} className="people-page">
      <header className="headline">
        <h1>People</h1>
        <p className="headline-sub">Who can open MoneyFlow and what they can do</p>
      </header>
      <QueryState isPending={people.isPending} isError={people.isError} error={people.error} data={people.data} refetch={people.refetch} isEmpty={() => false}>
        {(list) => {
          const oneOwner = list.filter((p) => p.listed && p.role === 'owner').length === 1;
          return (
            <>
              {GROUPS.map(({ title, has, review }) => {
                const members = list.filter(has);
                if (members.length === 0) return null;
                return (
                  <section key={title} className={review ? 'panel panel-review people-group' : 'panel panel-plain people-group'}>
                    <div className="panel-head">
                      <h2>{title}</h2>
                      <span className={review ? 'cnt cnt-strong' : 'cnt'}>{members.length}</span>
                    </div>
                    <ul className="people-list">
                      {members.map((p) => {
                        const onlyOwner = oneOwner && p.listed && p.role === 'owner';
                        const noteId = titleId + p.email;
                        return (
                          <li key={p.email} className="person">
                            <span className="person-letter" aria-hidden="true">{p.email.charAt(0).toUpperCase()}</span>
                            <div className="person-text">
                              <div className="person-name">
                                <span>{p.email}</span>
                                {p.you ? <span className="chip chip-ok">you</span> : null}
                                {p.listed ? null : <span className="chip chip-over">not on the list</span>}
                              </div>
                              <p id={noteId} className="person-note">{note(p, onlyOwner)}</p>
                            </div>
                            <RadioSegmented
                              label={p.email}
                              className="person-role"
                              options={ROLES}
                              value={p.role === 'waiting' ? null : p.role}
                              disabled={onlyOwner}
                              busy={save.isPending}
                              focusOnly
                              describedBy={onlyOwner ? noteId : undefined}
                              onChange={(role) => choose(p, role)}
                            />
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                );
              })}
              <p className="people-add">To add a person, add the address to the list on the Mac. Then it shows up here and waits for a role.</p>
            </>
          );
        }}
      </QueryState>
      {asked && ask ? (
        <Modal className="modal" labelledBy={titleId} onClose={() => setAsked(null)}>
          <h2 id={titleId} className="modal-title">{ask.title}</h2>
          <div className="people-ask">
            <p>{ask.lines[0]}</p>
            <p>{ask.lines[1]}</p>
          </div>
          <div className="modal-actions">
            <button type="button" className="btn btn-secondary" onClick={() => setAsked(null)}>Cancel</button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setAsked(null);
                save.mutate(asked);
              }}
            >
              {ask.ok}
            </button>
          </div>
        </Modal>
      ) : null}
      {failed ? <Toast message={failed} failed onDismiss={dismiss} /> : null}
    </div>
  );
}
