/* eslint-disable @typescript-eslint/no-unused-vars -- MF-52/T3 stub */
export type SalarySaved = { id: string; message: string; previous: { month: string; start: string } | null };

export type SalaryMonthFormProps = {
  id: string;
  canRemove: boolean;
  onClose: () => void;
  onSaved: (saved: SalarySaved) => void;
};

export function SalaryMonthForm(_props: SalaryMonthFormProps) {
  return null;
}

export function SalaryCards() {
  return null;
}
