import { useState } from 'react';
import { useTexts } from '../i18n';

export function SearchBox(props: { value: string; onSubmit: (text: string) => void }) {
  const t = useTexts();
  const [text, setText] = useState(props.value);
  return (
    <form
      role="search"
      className="field-box"
      onSubmit={(e) => {
        e.preventDefault();
        props.onSubmit(text);
      }}
    >
      <label>
        <span className="field-label">{t.common.search}</span>
        <input type="search" className="field" value={text} onChange={(e) => setText(e.target.value)} />
      </label>
    </form>
  );
}
