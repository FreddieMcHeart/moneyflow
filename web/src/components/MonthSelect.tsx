import { useTexts } from '../i18n';
import { Select } from './Select';

export function MonthSelect(props: { months: string[]; value: string; onChange: (m: string) => void }) {
  const { months, value, onChange } = props;
  const t = useTexts();
  return (
    <label className="field-box">
      <span className="field-label">{t.common.month}</span>
      <Select label={t.common.month} value={value} options={months.map((m) => ({ value: m, label: m }))} onChange={onChange} />
    </label>
  );
}
