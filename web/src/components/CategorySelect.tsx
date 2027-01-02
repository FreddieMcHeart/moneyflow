import { useTexts } from '../i18n';
import { Select } from './Select';

const ALL = '';

export function CategorySelect(props: {
  categories: string[];
  value: string | undefined;
  onChange: (c: string | undefined) => void;
}) {
  const { categories, value, onChange } = props;
  const t = useTexts();
  return (
    <label className="field-box">
      <span className="field-label">{t.txFields.category}</span>
      <Select
        label={t.txFields.category}
        value={value ?? ALL}
        options={[{ value: ALL, label: t.txFields.allCategories }, ...categories.map((c) => ({ value: c, label: c }))]}
        onChange={(v) => onChange(v === ALL ? undefined : v)}
      />
    </label>
  );
}
