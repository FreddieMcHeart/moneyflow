import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react';
import { KIND_NAMES } from '../accountKinds';
import type { AccountRow } from '../api';
import { AnchoredPopover } from '../components/AnchoredPopover';
import { useTexts } from '../i18n';
import { Select } from '../components/Select';
import { isShown, parseNumber, type AccountChoice, type BigNumber } from '../sidebarAccounts';

export type SidebarAccountPickerProps = {
  accounts: AccountRow[];
  choice: AccountChoice;
  onChange: (id: string, shown: boolean) => void;
  anchor: RefObject<HTMLElement | null>;
  number: BigNumber;
  onNumber: (n: BigNumber) => void;
};

// the order of the Accounts page
const GROUPS: AccountRow['kind'][] = ['bank', 'cash', 'investment', 'debt'];

const boxes = (root: HTMLElement | null) => [...(root?.querySelectorAll('input') ?? [])];
const select = (root: HTMLElement | null) => root?.querySelector<HTMLElement>('[role="combobox"]');

export function SidebarAccountPicker({ accounts, choice, onChange, anchor, number, onNumber }: SidebarAccountPickerProps) {
  const t = useTexts();
  const numbers = [{ value: 'total', label: t.accountPicker.total }, ...KIND_NAMES.map(([value, label]) => ({ value, label }))];
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const id = useId();
  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  useLayoutEffect(() => {
    if (open) select(body.current)?.focus({ preventScroll: true });
  }, [open]);

  // the panel sits at the end of the body, so Tab past its ends would leave the page's order
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== 'Tab') return;
    if (e.target !== (e.shiftKey ? select(body.current) : boxes(body.current).at(-1))) return;
    e.preventDefault();
    close();
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        className="btn side-bal-choose"
        aria-label={t.accountPicker.chooseLabel}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        {t.accountPicker.choose}
      </button>
      {open ? (
        <AnchoredPopover anchor={anchor} side="right" label={t.accountPicker.title} onDismiss={(by) => (by === 'key' ? close() : setOpen(false))}>
          <div ref={body} className="side-pick" onKeyDown={onKeyDown}>
            <div className="side-pick-title">{t.accountPicker.title}</div>
            <div className="side-pick-number">
              <div className="side-pick-group-title">{t.accountPicker.bigNumber}</div>
              <Select label={t.accountPicker.bigNumber} value={number} options={numbers} onChange={(v) => onNumber(parseNumber(v))} />
            </div>
            {GROUPS.map((kind) => {
              const rows = accounts.filter((a) => a.kind === kind);
              return rows.length ? (
                <div key={kind} className="side-pick-group" role="group" aria-labelledby={id + kind}>
                  <div id={id + kind} className="side-pick-group-title">
                    {kind === 'debt' ? t.accountPicker.peopleWhoOweMe : t.accountKinds[kind]}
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
            <div className="side-pick-note">{t.accountPicker.note}</div>
          </div>
        </AnchoredPopover>
      ) : null}
    </>
  );
}
