"""Penpot design tokens -> web/src/styles/tokens.css.

Run from the repo root with the JSON from Penpot's Tokens panel (Export, one file):

    uv run python -m tools.penpot_tokens <export.json>          # write tokens.css
    uv run python -m tools.penpot_tokens <export.json> --check  # exit 1 if it would change

Set "light" fills `:root`, set "dark" fills `:root[data-theme="dark"]`. A token
`<group>.<name>` sets `--<name>` only where that var already exists in that block:
nothing is added or removed, so a token with no var is skipped. A var holding
`var(--x)` keeps it while `--x` still resolves to the token's value. A value that
means the same as the CSS text (`#0000000a` vs `rgba(0, 0, 0, 0.04)`, `14` vs
`14px`) leaves the text as it is.
"""

import argparse
import json
import re
import sys
from pathlib import Path

CSS = Path(__file__).resolve().parents[2] / "web/src/styles/tokens.css"
DEFAULT_EXPORT = Path(__file__).resolve().parents[2] / "web/src/styles/penpot-tokens.json"
BOARD_ONLY = ()
HAND_VARS = {"light": set(), "dark": set()}
BLOCKS = {"light": ":root {", "dark": ':root[data-theme="dark"] {'}
DECL = re.compile(r"(--([\w-]+):\s*)([^;]+?)(\s*;)")
VAR = re.compile(r"var\(--([\w-]+)\)")
REF = re.compile(r"\{[\w-]+\.([\w-]+)\}")
NUM = re.compile(r"-?\d+(\.\d+)?")


def _flatten(node, prefix=""):
    out = {}
    for key, val in node.items():
        if key.startswith("$") or not isinstance(val, dict):
            continue
        if "$value" in val or "value" in val:
            out[prefix + key] = str(val.get("$value", val.get("value")))
        else:
            out.update(_flatten(val, f"{prefix}{key}."))
    return out


def load_sets(data):
    """Token sets as {set: {"group.name": value}}; Penpot's nested export or a flat dump."""
    sets = data.get("sets", data)
    missing = [s for s in BLOCKS if s not in sets]
    if missing:
        sys.exit(f"export has no token set {missing}; found {sorted(k for k in sets if not k.startswith('$'))}")
    return {s: _flatten(sets[s]) for s in BLOCKS}


def _rgba(text):
    t = text.strip().lower()
    if t == "transparent":
        return (0, 0, 0, 0)
    if re.fullmatch(r"#[0-9a-f]{3,8}", t) and len(t) in (4, 5, 7, 9):
        h = t[1:] if len(t) > 5 else "".join(c * 2 for c in t[1:])
        a = int(h[6:8], 16) if len(h) == 8 else 255
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)
    m = re.fullmatch(r"rgba?\(([^)]*)\)", t)
    if not m:
        return None
    parts = [p for p in re.split(r"[\s,/]+", m.group(1)) if p]
    if len(parts) not in (3, 4):
        return None
    alpha = parts[3] if len(parts) == 4 else "1"
    alpha = float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha)
    return (*(int(p) for p in parts[:3]), round(alpha * 255))


def _same(a, b):
    if a.strip() == b.strip():
        return True
    ca, cb = _rgba(a), _rgba(b)
    if ca and cb:
        return ca[:3] == cb[:3] and abs(ca[3] - cb[3]) <= 1
    na, nb = a.strip().removesuffix("px"), b.strip().removesuffix("px")
    return bool(NUM.fullmatch(na) and NUM.fullmatch(nb)) and float(na) == float(nb)


def _css_value(token):
    ref = REF.fullmatch(token.strip())
    if ref:
        return f"var(--{ref.group(1)})"
    return token + "px" if NUM.fullmatch(token.strip()) else token


def _spans(css):
    """(set, start, end) of each block body."""
    out = []
    for name, head in BLOCKS.items():
        start = css.index(head) + len(head)
        out.append((name, start, css.index("}", start)))
    return out


def _resolve(text, blocks, name, seen=()):
    m = VAR.fullmatch(text.strip())
    if not m or m.group(1) in seen:
        return text
    for scope in (name, "light"):  # dark inherits from :root
        if m.group(1) in blocks[scope]:
            return _resolve(blocks[scope][m.group(1)], blocks, scope, (*seen, m.group(1)))
    return text


def apply(css, sets):
    """tokens.css text with the token values written in."""
    tokens = {s: {k.split(".", 1)[-1]: v for k, v in sets[s].items()} for s in BLOCKS}
    spans = _spans(css)
    blocks = {s: {m.group(2): m.group(3) for m in DECL.finditer(css, a, b)} for s, a, b in spans}
    pending = []
    for s in BLOCKS:
        for var, old in blocks[s].items():
            token = tokens[s].get(var)
            if token is None:
                continue
            new = _css_value(token)
            if VAR.fullmatch(old.strip()) and not VAR.fullmatch(new):
                pending.append((s, var, old, new))
            elif not _same(old, new):
                blocks[s][var] = new
    for s, var, old, new in pending:  # after the literals, so a moved target is seen
        if not _same(_resolve(old, blocks, s), new):
            blocks[s][var] = new
    out, pos = [], 0
    for s, a, b in spans:
        out.append(css[pos:a])
        out.append(DECL.sub(lambda m: m.group(1) + blocks[s][m.group(2)] + m.group(4), css[a:b]))
        pos = b
    out.append(css[pos:])
    return "".join(out)


def coverage_errors(css, sets, hand_vars):
    return []


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m tools.penpot_tokens", description="Penpot design tokens -> tokens.css")
    p.add_argument("export", type=Path, help="JSON exported from Penpot's Tokens panel")
    p.add_argument("--css", type=Path, default=CSS, help="tokens.css to update")
    p.add_argument("--check", action="store_true", help="change nothing; exit 1 if the file would change")
    args = p.parse_args(argv)
    sets = load_sets(json.loads(args.export.read_text()))
    css = args.css.read_text()
    new = apply(css, sets)
    old_lines, new_lines = css.splitlines(), new.splitlines()
    changed = [f"  {o.strip()}  ->  {n.strip()}" for o, n in zip(old_lines, new_lines) if o != n]
    blocks = {s: {m.group(2) for m in DECL.finditer(css, a, b)} for s, a, b in _spans(css)}
    for s in BLOCKS:
        skipped = sorted(k for k in sets[s] if k.split(".", 1)[-1] not in blocks[s])
        print(f"{s}: {len(sets[s])} tokens, {len(skipped)} with no var here (skipped): {', '.join(skipped) or '-'}")
    print(f"{len(changed)} line(s) {'would change' if args.check else 'changed'}")
    print("\n".join(changed)) if changed else None
    if args.check:
        return 1 if changed else 0
    if changed:
        args.css.write_text(new)
    return 0
