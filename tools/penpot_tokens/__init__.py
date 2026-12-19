"""Penpot design tokens -> web/src/styles/tokens.css.

The token sets of the main Penpot file are read by `read_penpot.js` (a session
runs it through the Penpot MCP `execute_code` tool) and saved as
`web/src/styles/penpot-tokens.json`, which is committed. From the repo root:

    uv run python -m tools.penpot_tokens             # read the default export, write tokens.css
    uv run python -m tools.penpot_tokens <export.json> [--css PATH]
    uv run python -m tools.penpot_tokens --check     # change nothing; exit 1 if it would change

Set "light" fills `:root`, set "dark" fills `:root[data-theme="dark"]`. A token
`<group>.<name>` sets `--<name>` (group `font-size` sets `--fs-<name>`) only where that
var already exists in that block; nothing is added or removed. A var holding `var(--x)`
keeps it while `--x` still resolves to the token's value. A value that means the same as
the CSS text (`#0000000a` vs `rgba(0, 0, 0, 0.04)`, `14` vs `14px`) leaves the text as it is.

Nothing is skipped silently. `coverage_errors` reports: a token with no var; a var with no
token that is not listed in HAND_VARS; a dark token with no dark var whose value differs from
the light var's text resolved in dark scope (what the browser shows in dark). Tokens starting with a BOARD_ONLY prefix (`color.cat-`) are the category
colours of the Penpot boards; in the app a category's colour comes from category data, so
they are not compared, but only when tokens.css has no var for them in that block (a
`color.cat-none` with a `--cat-none` var is a normal token).

Exit codes: 0 done (or --check and nothing would change); 1 --check and the file would
change; 2 a coverage error (nothing written) or bad input (missing set, unreadable JSON).
"""

import argparse
import json
import re
import sys
from pathlib import Path

CSS = Path(__file__).resolve().parents[2] / "web/src/styles/tokens.css"
DEFAULT_EXPORT = Path(__file__).resolve().parents[2] / "web/src/styles/penpot-tokens.json"
BOARD_ONLY = ("color.cat-",)
# Vars with no token on purpose; any other var without a token is an error.
HAND_VARS = {
    "light": {"f-ui", "f-num", "s1", "s2", "s3", "s4", "s5", "s6", "s8", "page-glow", "row-hover"},
    "dark": {"f-num", "page-glow", "row-hover"},
}
PREFIX = {"font-size": "fs-"}
BLOCKS = {"light": ":root {", "dark": ':root[data-theme="dark"] {'}
DECL = re.compile(r"(--([\w-]+):\s*)([^;]+?)(\s*;)")
VAR = re.compile(r"var\(--([\w-]+)\)")
REF = re.compile(r"\{[\w-]+\.([\w-]+)\}")
NUM = re.compile(r"-?\d+(\.\d+)?")


class _Unitless(str):
    """Value of a token typed "number": written to CSS without a unit."""


def _flatten(node, prefix=""):
    out = {}
    for key, val in node.items():
        if key.startswith("$") or not isinstance(val, dict):
            continue
        if "$value" in val or "value" in val:
            text = str(val.get("$value", val.get("value")))
            kind = val.get("$type", val.get("type"))
            out[prefix + key] = _Unitless(text) if kind == "number" else text
        else:
            out.update(_flatten(val, f"{prefix}{key}."))
    return out


def load_sets(data):
    """Token sets as {set: {"group.name": value}}; Penpot's nested export or a flat dump."""
    sets = data.get("sets", data)
    missing = [s for s in BLOCKS if s not in sets]
    if missing:
        found = sorted(k for k in sets if not k.startswith("$"))
        raise ValueError(f"export has no token set {missing}; found {found}")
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


def _var(name):
    """CSS var name for token "<group>.<name>"."""
    group = name.split(".", 1)[0] if "." in name else ""
    return PREFIX.get(group, "") + name.split(".", 1)[-1]


def _css_value(token):
    ref = REF.fullmatch(token.strip())
    if ref:
        return f"var(--{ref.group(1)})"
    if isinstance(token, _Unitless):
        return str(token)
    return token + "px" if NUM.fullmatch(token.strip()) else token


def _spans(css):
    """(set, start, end) of each block body."""
    out = []
    for name, head in BLOCKS.items():
        at = css.find(head)
        if at < 0:
            raise ValueError(f"no {head!r} block for set {name!r}")
        start = at + len(head)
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
    tokens = {s: {_var(k): v for k, v in sets[s].items()} for s in BLOCKS}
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


def _blocks(css):
    return {s: {m.group(2): m.group(3) for m in DECL.finditer(css, a, b)} for s, a, b in _spans(css)}


def _is_board_only(name, block):
    """A BOARD_ONLY-prefixed token with no var in this CSS block."""
    return name.startswith(tuple(BOARD_ONLY)) and _var(name) not in block


def coverage_errors(css, sets, hand_vars):
    """Sorted error lines, each starting with its set name; [] when every token and var is accounted for."""
    blocks = _blocks(css)
    out_blocks = _blocks(apply(css, sets))
    errors = []
    for s in BLOCKS:
        seen = set()
        for name, value in sets[s].items():
            if _is_board_only(name, blocks[s]):
                continue
            var = _var(name)
            seen.add(var)
            if var in blocks[s]:
                continue
            if s == "dark" and var in blocks["light"]:
                # the dark block inherits the :root text, but the browser resolves its var() in dark scope
                light = _resolve(out_blocks["light"][var], out_blocks, "dark")
                want = _resolve(_css_value(value), out_blocks, "dark")
                if _same(light, want):
                    continue
                errors.append(f"{s}: token {name} = {value} has no dark var and differs from --{var} as dark resolves it = {light}")
                continue
            errors.append(f"{s}: token {name} has no var --{var}")
        for var in blocks[s]:
            if var not in seen and var not in hand_vars.get(s, ()):
                errors.append(f"{s}: var --{var} has no token and is not in HAND_VARS")
    return sorted(errors)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m tools.penpot_tokens", description="Penpot design tokens -> tokens.css")
    p.add_argument("export", type=Path, nargs="?", help=f"token export JSON (default {DEFAULT_EXPORT})")
    p.add_argument("--css", type=Path, default=CSS, help="tokens.css to update")
    p.add_argument("--check", action="store_true", help="change nothing; exit 1 if the file would change")
    args = p.parse_args(argv)
    export = args.export or DEFAULT_EXPORT
    try:
        sets = load_sets(json.loads(export.read_text()))
    except (OSError, ValueError, AttributeError) as e:  # JSONDecodeError is a ValueError
        print(f"{export}: {e}", file=sys.stderr)
        return 2
    try:
        css = args.css.read_text()
        css_blocks = _blocks(css)
    except (OSError, ValueError) as e:
        print(f"{args.css}: {e}", file=sys.stderr)
        return 2
    errors = coverage_errors(css, sets, HAND_VARS)
    for s in BLOCKS:
        board = sum(_is_board_only(n, css_blocks[s]) for n in sets[s])
        n_err = sum(e.startswith(f"{s}: ") for e in errors)
        print(f"{s}: {len(sets[s])} tokens, {board} board-only, {n_err} errors")
    if errors:
        print("\n".join(errors))
        return 2
    new = apply(css, sets)
    changed = [f"  {o.strip()}  ->  {n.strip()}" for o, n in zip(css.splitlines(), new.splitlines()) if o != n]
    print(f"{len(changed)} line(s) {'would change' if args.check else 'changed'}")
    if changed:
        print("\n".join(changed))
    if args.check:
        return 1 if changed else 0
    if changed:
        args.css.write_text(new)
    return 0
