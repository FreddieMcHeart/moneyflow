// Run by a Claude session with mcp__penpot__execute_code, on its own tab with the file open.
// Reads the token sets "light" and "dark" (Token.value as typed, never resolvedValue); writes nothing.
// The session saves the returned string as web/src/styles/penpot-tokens.json.
const sets = penpot.library.local.tokens.sets;
const out = {};
for (const name of ["light", "dark"]) {
  const set = sets.find((s) => s.name === name);
  if (!set) throw new Error(`token set "${name}" missing; found ${sets.map((s) => s.name).join(", ")}`);
  out[name] = {};
  for (const t of set.tokens.slice().sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))) {
    out[name][t.name] = { $value: t.value, $type: t.type };
  }
}
return JSON.stringify({ sets: out }, null, 2) + "\n";
