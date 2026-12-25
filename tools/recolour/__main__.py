"""python -m tools.recolour apply|check FILE --db URL"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from moneyflow.storage import store
from moneyflow.storage.mongo_checks import CATEGORY_COLOUR_PATTERN
from tools.signed_in import one_line_sign_in


def _refusal(wanted: object, names: frozenset[str]) -> str | None:
    """The reason apply must not write, or None."""
    if not isinstance(wanted, dict):
        return "file must be a JSON object of string to string"
    not_text = sorted(k for k, v in wanted.items() if not isinstance(v, str))
    if not_text:
        return f"value is not a string: {', '.join(not_text)}"
    bad = sorted(k for k, v in wanted.items() if not re.fullmatch(CATEGORY_COLOUR_PATTERN, v))
    if bad:
        return f"colour does not match {CATEGORY_COLOUR_PATTERN}: {', '.join(bad)}"
    if wanted.keys() != names:
        return f"names differ from the store: {', '.join(sorted(wanted.keys() ^ names))}"
    return None


def apply(conn: store.Connection, wanted: dict[str, str]) -> tuple[int, int]:
    """Set every differing colour; returns (changed, total)."""
    stored = store.load_category_colours(conn)
    changed = [name for name, colour in wanted.items() if stored.get(name) != colour]
    for name in changed:
        store.set_category_colour(conn, name, wanted[name])
    return len(changed), len(wanted)


def check(conn: store.Connection, wanted: dict[str, str]) -> list[str]:
    stored = store.load_category_colours(conn)
    names = store.load_category_names(conn)
    lines = []
    for name in sorted(wanted.keys() | names):
        if name not in names:
            lines.append(f"{name}: missing in store")
        elif name not in wanted:
            lines.append(f"{name}: missing in file")
        elif stored.get(name) != wanted[name]:
            lines.append(f"{name}: store {stored.get(name, 'none')}, file {wanted[name]}")
    return lines


@one_line_sign_in
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.recolour")
    parser.add_argument("command", choices=("apply", "check"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--db", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    try:
        wanted = json.loads(args.file.read_text())
    except (OSError, ValueError) as exc:
        parser.error(f"cannot read {args.file}: {exc}")
    with store.connect(args.db) as conn:
        if args.command == "apply":
            reason = _refusal(wanted, store.load_category_names(conn))
            if reason:
                parser.error(reason)
            try:
                print("changed %d of %d" % apply(conn, wanted))
            except store.NotLive as refusal:
                print(f"recolour: {refusal}", file=sys.stderr)
                return 1
            return 0
        lines = check(conn, wanted)
    for line in lines:
        print(line)
    print(f"{len(lines)} differences")
    return 1 if lines else 0


if __name__ == "__main__":
    raise SystemExit(main())
