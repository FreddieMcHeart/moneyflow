import { Select } from './Select';

const ALL = '';

export function CategorySelect(props: {
  categories: string[];
  value: string | undefined;
  onChange: (c: string | undefined) => void;
}) {
  const { categories, value, onChange } = props;
  return (
    <label className="field-box">
      <span className="field-label">Category</span>
      <Select
        label="Category"
        value={value ?? ALL}
        options={[{ value: ALL, label: 'All categories' }, ...categories.map((c) => ({ value: c, label: c }))]}
        onChange={(v) => onChange(v === ALL ? undefined : v)}
      />
    </label>
  );
}
