import { type KeyboardEvent } from 'react';

const STEP: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

// A segmented radiogroup. Roving tabindex: the checked radio (the first, when none is) is the one tab stop.
// Arrows move the choice; with `focusOnly` they move the focus and Space or Enter chooses.
// `busy` ignores a choice with aria-disabled, not disabled, so the focus stays.
export function RadioSegmented<T extends string>({ label, options, value, disabled, busy, focusOnly, describedBy, className, onChange }: {
  label: string;
  options: readonly (readonly [T, string])[];
  value: T | null;
  disabled?: boolean;
  busy?: boolean;
  focusOnly?: boolean;
  describedBy?: string;
  className?: string;
  onChange: (value: T) => void;
}) {
  const checked = options.findIndex(([v]) => v === value);
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = STEP[e.key];
    if (step === undefined) return;
    e.preventDefault();
    const radios = [...e.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]')];
    const next = Math.max(0, Math.min(options.length - 1, radios.indexOf(e.target as HTMLElement) + step));
    if (!focusOnly) onChange(options[next]![0]);
    radios[next]?.focus();
  };
  return (
    <div className={className ? 'segmented ' + className : 'segmented'} role="radiogroup" aria-label={label} aria-describedby={describedBy} onKeyDown={onKeyDown}>
      {options.map(([v, text], i) => (
        <button key={v} type="button" role="radio" aria-checked={v === value} tabIndex={i === Math.max(checked, 0) ? 0 : -1} disabled={disabled} aria-disabled={busy || undefined} onClick={busy ? undefined : () => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  );
}
