const ALL = '';

export function CategorySelect(props: {
  categories: string[];
  value: string | undefined;
  onChange: (c: string | undefined) => void;
}) {
  const { categories, value, onChange } = props;
  return (
    <label className="field">
      <span className="field-label">Category</span>
      <select value={value ?? ALL} onChange={(e) => onChange(e.target.value === ALL ? undefined : e.target.value)}>
        <option value={ALL}>All categories</option>
        {categories.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
    </label>
  );
}
