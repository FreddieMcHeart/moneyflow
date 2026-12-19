import { Select } from './Select';

export function MonthSelect(props: { months: string[]; value: string; onChange: (m: string) => void }) {
  const { months, value, onChange } = props;
  return (
    <label className="field-box">
      <span className="field-label">Month</span>
      <Select label="Month" value={value} options={months.map((m) => ({ value: m, label: m }))} onChange={onChange} />
    </label>
  );
}
