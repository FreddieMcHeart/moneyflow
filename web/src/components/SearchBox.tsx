import { useState } from 'react';

export function SearchBox(props: { value: string; onSubmit: (text: string) => void }) {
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
        <span className="field-label">Search</span>
        <input type="search" className="field" value={text} onChange={(e) => setText(e.target.value)} />
      </label>
    </form>
  );
}
