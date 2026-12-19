import { createPortal } from 'react-dom';
import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from 'react';

// colourStyle: the category's CSS variables from colourOf, so the dot follows the theme like the category chips
export type SelectOption = { value: string; label: string; colour?: string; colourStyle?: CSSProperties };

const dotStyle = (o: SelectOption): CSSProperties => ({ ...o.colourStyle, backgroundColor: o.colour ?? 'var(--cat)' });
export type SelectProps = {
  label: string; // accessible name; visible label is the caller's
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string; // shown when value matches no option
  disabled?: boolean;
  autoFocus?: boolean;
  className?: string;
};

const MAX_LIST = 240;

function Chevron() {
  return (
    <svg className="select-chevron" aria-hidden="true" width="10" height="6" viewBox="0 0 10 6" fill="none">
      <path d="M1 1l4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function Check() {
  return (
    <svg className="select-check" data-testid="select-check" aria-hidden="true" width="12" height="10" viewBox="0 0 12 10" fill="none">
      <path d="M1 5l3.5 3.5L11 1.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

// The popover piece: a listbox under its anchor that flips up when there is no room below. Rendered only while open.
// Rendered into document.body: a parent with overflow or container-type (.panel, main) would clip or offset it.
function Popover({ id, anchor, listRef: ref, children }: { id: string; anchor: React.RefObject<HTMLElement | null>; listRef: React.RefObject<HTMLUListElement | null>; children: React.ReactNode }) {
  const [up, setUp] = useState(false);
  // Fixed against the trigger, so a clipping (overflow) parent such as a table row cannot cut the list.
  const [pos, setPos] = useState<CSSProperties>({ position: 'fixed' });
  useLayoutEffect(() => {
    const place = () => {
      // clientWidth, not innerWidth: a wide table can make the layout viewport wider than the screen.
      const vw = document.documentElement.clientWidth;
      const vh = document.documentElement.clientHeight;
      const a = anchor.current;
      const el = ref.current;
      if (!a || !el) return;
      const r = a.getBoundingClientRect();
      const gap = parseFloat(getComputedStyle(el).getPropertyValue('--s1')) || 0;
      const need = Math.min(el.scrollHeight, MAX_LIST);
      const below = vh - r.bottom;
      const flip = below < need && r.top > below;
      const minWidth = Math.min(r.width, vw - 2 * gap);
      const left = Math.max(gap, Math.min(r.left, vw - Math.max(el.offsetWidth, minWidth) - gap));
      setUp(flip);
      setPos(
        flip
          ? { position: 'fixed', left, minWidth, top: 'auto', bottom: vh - r.top + gap }
          : { position: 'fixed', left, minWidth, top: r.bottom + gap, bottom: 'auto' },
      );
    };
    place();
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    return () => {
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  }, [anchor, ref]);
  return createPortal(
    <ul ref={ref} id={id} role="listbox" style={pos} className={up ? 'select-list is-up' : 'select-list'}>
      {children}
    </ul>,
    document.body,
  );
}

export function Select({ label, value, options, onChange, placeholder, disabled, autoFocus, className }: SelectProps) {
  const uid = useId();
  const listId = uid + '-list';
  const optId = (i: number) => uid + '-opt-' + i;
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [open, setOpen] = useState(false);
  const selected = options.findIndex((o) => o.value === value);
  const [active, setActive] = useState(0);

  const openList = () => {
    if (disabled) return;
    setActive(selected >= 0 ? selected : 0);
    setOpen(true);
  };
  const close = () => setOpen(false);
  const pick = (i: number) => {
    const o = options[i];
    close();
    trigger.current?.focus();
    if (o && o.value !== value) onChange(o.value); // a native select fires no change on the same value
  };

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      const n = e.target as Node;
      if (root.current && !root.current.contains(n) && !list.current?.contains(n)) setOpen(false);
    };
    document.addEventListener('mousedown', away);
    return () => document.removeEventListener('mousedown', away);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const el = document.getElementById(optId(active));
    if (el && typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'nearest' });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, active]);

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (disabled || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    if (!open) {
      if (k === 'Enter' || k === ' ' || k === 'ArrowDown' || k === 'ArrowUp') {
        e.preventDefault();
        openList();
      }
      return;
    }
    const last = options.length - 1;
    if (k === 'Tab') {
      close();
    } else if (k === 'Enter' || k === ' ') {
      e.preventDefault();
      pick(active);
    } else if (k === 'ArrowDown') {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, last));
    } else if (k === 'ArrowUp') {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (k === 'Home') {
      e.preventDefault();
      setActive(0);
    } else if (k === 'End') {
      e.preventDefault();
      setActive(last);
    } else if (k === 'Escape') {
      e.preventDefault();
      close();
    } else if (k.length === 1) {
      const ch = k.toLowerCase();
      for (let n = 1; n <= options.length; n++) {
        const i = (active + n) % options.length;
        if (options[i]?.label.toLowerCase().startsWith(ch)) {
          setActive(i);
          break;
        }
      }
    }
  };

  const current = selected >= 0 ? options[selected] : undefined;
  const cls = ['select-trigger', className, !current && placeholder ? 'is-placeholder' : '', open ? 'is-open' : '']
    .filter(Boolean)
    .join(' ');

  return (
    <div className="select" ref={root}>
      <button
        ref={trigger}
        type="button"
        role="combobox"
        className={cls}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open ? optId(active) : undefined}
        aria-label={label}
        disabled={disabled}
        autoFocus={autoFocus}
        onClick={() => (open ? close() : openList())}
        onKeyDown={onKeyDown}
      >
        {current && (current.colour || current.colourStyle) ? <span className="select-dot" aria-hidden="true" style={dotStyle(current)} /> : null}
        <span className="select-value">{current ? current.label : (placeholder ?? '')}</span>
        <Chevron />
      </button>
      {open ? (
        <Popover id={listId} anchor={trigger} listRef={list}>
          {options.map((o, i) => (
            <li
              key={o.value}
              id={optId(i)}
              role="option"
              aria-selected={i === selected}
              className={i === active ? 'select-option is-active' : 'select-option'}
              onMouseEnter={() => setActive(i)}
              onMouseDown={(e) => e.preventDefault()}
              onClick={(e) => {
                e.preventDefault(); // inside a <label>, a click would re-activate the trigger
                pick(i);
              }}
            >
              {o.colour || o.colourStyle ? <span className="select-dot" data-testid="select-dot" aria-hidden="true" style={dotStyle(o)} /> : null}
              <span className="select-label">{o.label}</span>
              {i === selected ? <Check /> : null}
            </li>
          ))}
        </Popover>
      ) : null}
    </div>
  );
}
