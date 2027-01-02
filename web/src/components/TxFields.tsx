import type { CategoriesScreen } from "../api";
import { useCategoryColour } from "../categoryColour";
import { useTexts } from "../i18n";
import { Select } from "./Select";

// The fields of a ruling on one transaction: the editor of Transactions and the windows of a held row.
export function CategoryFields({ entries, category, sub, onCategory, onSub }: {
  entries: CategoriesScreen["categories"];
  category: string;
  sub: string; // "" is none
  onCategory: (v: string) => void; // the caller clears the subcategory
  onSub: (v: string) => void;
}) {
  const t = useTexts();
  const colourOf = useCategoryColour();
  const subs = (entries.find((c) => c.category === category)?.subcategories ?? []).filter((s): s is string => !!s);
  return (
    <>
      <div className="field-box">
        <span className="field-label" aria-hidden="true">{t.txFields.category}</span>
        <Select
          label={t.txFields.category}
          value={category}
          placeholder={t.txFields.choose}
          options={entries.map((c) => ({ value: c.category, label: c.category, colourStyle: colourOf(c.category) }))}
          onChange={onCategory}
        />
      </div>
      <div className="field-box">
        <span className="field-label" aria-hidden="true">{t.txFields.subcategory}</span>
        <Select label={t.txFields.subcategory} value={sub} options={[{ value: "", label: t.txFields.none }, ...subs.map((s) => ({ value: s, label: s }))]} onChange={onSub} />
      </div>
    </>
  );
}

export function ReasonField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const t = useTexts();
  return (
    <label className="field-box">
      <span className="field-label">{t.txFields.reason}</span>
      <input
        className="field"
        autoFocus
        maxLength={200}
        placeholder={t.txFields.reasonExample}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}
