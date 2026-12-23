import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react';
import type { AccountRow } from '../api';
import { AnchoredPopover } from '../components/AnchoredPopover';
import { isShown, type AccountChoice } from '../sidebarAccounts';

export type SidebarAccountPickerProps = {
  accounts: AccountRow[];
  choice: AccountChoice;
  onChange: (id: string, shown: boolean) => void;
  anchor: RefObject<HTMLElement | null>;
};

// the order of the Accounts page
const GROUPS: [AccountRow['kind'], string][] = [
  ['bank', 'Bank accounts'],
  ['cash', 'Cash'],
  ['investment', 'Investments'],
  ['debt', 'People who owe me'],
];

const boxes = (root: HTMLElement | null) => [...(root?.querySelectorAll('input') ?? [])];

export function SidebarAccountPicker({ accounts, choice, onChange, anchor }: SidebarAccountPickerProps) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const id = useId();
  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  useLayoutEffect(() => {
    if (open) boxes(body.current)[0]?.focus({ preventScroll: true });
  }, [open]);

  // the panel sits at the end of the body, so Tab past its ends would leave the page's order
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== 'Tab') return;
    const all = boxes(body.current);
    if (e.target !== all[e.shiftKey ? 0 : all.length - 1]) return;
    e.preventDefault();
    close();
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        className="btn side-bal-choose"
        aria-label="Choose accounts for the sidebar"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        Choose
      </button>
      {open ? (
        <AnchoredPopover anchor={anchor} side="right" label="Shown in the sidebar" onDismiss={(by) => (by === 'key' ? close() : setOpen(false))}>
          <div ref={body} className="side-pick" onKeyDown={onKeyDown}>
            <div className="side-pick-title">Shown in the sidebar</div>
            {GROUPS.map(([kind, title]) => {
              const rows = accounts.filter((a) => a.kind === kind);
              return rows.length ? (
                <div key={kind} className="side-pick-group" role="group" aria-labelledby={id + kind}>
                  <div id={id + kind} className="side-pick-group-title">
                    {title}
                  </div>
                  {rows.map((a) => (
                    <label key={a.id} className="side-pick-row">
                      <input type="checkbox" checked={isShown(a, choice)} onChange={(e) => onChange(a.id, e.target.checked)} />
                      <span>{a.name}</span>
                    </label>
                  ))}
                </div>
              ) : null;
            })}
            <div className="side-pick-note">The total always counts every account</div>
          </div>
        </AnchoredPopover>
      ) : null}
    </>
  );
}
