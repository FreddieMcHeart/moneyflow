export function MonthSelect(props: { months: string[]; value: string; onChange: (m: string) => void }) {
  const { months, value, onChange } = props;
  return (
    <label className="field">
      Month
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {months.map((m) => (
          <option key={m} value={m}>
            {m}
          </option>
        ))}
      </select>
    </label>
  );
}
