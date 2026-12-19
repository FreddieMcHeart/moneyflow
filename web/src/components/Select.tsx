export type SelectOption = { value: string; label: string; colour?: string };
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

// RED STUB (MF-38/T4): the real component is the green step.
export function Select(_props: SelectProps) {
  return null;
}
