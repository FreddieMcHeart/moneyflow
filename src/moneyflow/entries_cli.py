"""The `entries` command: its arguments, its input and what it prints; the work is in services/entries.py.

A refusal is raised, never printed here: __main__ turns it into one line on stderr and exit 1.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from moneyflow.services import entries
from moneyflow.services.change import apply_change, difference, preview
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.storage import store

_DRY_RUN_HELP = ("print what would change and write nothing; the store's own check runs only on a real run, "
                 "so the real run can still be refused")


def one_line(text: str) -> str:
    """Text for one line of a terminal: line breaks and other control characters become spaces."""
    return "".join(c if c.isprintable() else " " for c in text)


def add_parser(commands, default_db: str | None) -> None:
    parser = commands.add_parser("entries", help="change the entries that have no screen")
    # --db is known here too: without it "entries --db URL" reads the URL as an action and the usage error prints it
    parser.add_argument("--db", default=default_db)
    actions = parser.add_subparsers(dest="action", required=True)

    def action(name: str, help: str, *, kind: bool = False, writes: bool = False) -> argparse.ArgumentParser:
        sub = actions.add_parser(name, help=help, description=help)
        sub.add_argument("--db", default=argparse.SUPPRESS)  # keeps the one given before the action
        if kind:
            sub.add_argument("kind", metavar="KIND", choices=entries.KINDS, help=", ".join(entries.KINDS))
        if writes:
            sub.add_argument("--dry-run", action="store_true", help=_DRY_RUN_HELP)
        return sub

    action("list", "print the entries of one kind as JSON lines", kind=True)
    action("set", "add or replace one entry from a JSON object", kind=True, writes=True).add_argument(
        "file", metavar="FILE", help="the JSON file, - for stdin")
    action("remove", "delete one entry", kind=True, writes=True).add_argument("key", metavar="KEY")
    action("log", "print the changes, newest first")
    action("undo", "put back what was there before a change", writes=True).add_argument(
        "number", metavar="NUMBER", type=int)


def _no_constant(name: str) -> None:
    raise EntryRefused("broken JSON: NaN and Infinity are not numbers")


def _unique(pairs: list[tuple[str, object]]) -> dict:
    found = dict(pairs)
    if len(found) < len(pairs):
        raise EntryRefused("broken JSON: a key is repeated in an object")
    return found


def _read(path: str) -> object:
    """The JSON of the file or of stdin; no refusal quotes what is in it."""
    try:
        data = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
    except OSError as error:
        raise EntryRefused(f"cannot read {path}: {error.strerror}") from error
    try:
        found = json.loads(data.decode(), parse_constant=_no_constant, object_pairs_hook=_unique)
        json.dumps(found, ensure_ascii=False).encode()  # half of a surrogate pair is valid JSON and not text
        return found
    except UnicodeError as error:
        raise EntryRefused("the entry is not UTF-8") from error
    except json.JSONDecodeError as error:
        raise EntryRefused(f"broken JSON at line {error.lineno} column {error.colno}") from error
    except EntryRefused:
        raise
    except (ValueError, RecursionError) as error:  # a number with thousands of digits, or too deep
        raise EntryRefused("broken JSON: a number is too long or the nesting too deep") from error


def _list(conn: store.Connection, args: argparse.Namespace) -> None:
    for entry in entries.listing(conn, args.kind):
        print(json.dumps(entry, ensure_ascii=False))


def _log(conn: store.Connection, args: argparse.Namespace) -> None:
    for c in entries.log(conn):
        what = "added" if not c.before else "removed" if not c.after else "changed"
        line = {"number": c.seq, "time": c.created_at.isoformat(), "kind": c.kind, "key": c.key, "change": what}
        print(json.dumps(line, ensure_ascii=False))


def _proposal(conn: store.Connection, args: argparse.Namespace):
    if args.action == "set":
        return entries.to_set(conn, args.kind, _read(args.file))
    if args.action == "remove":
        return entries.to_remove(conn, args.kind, args.key)
    return entries.to_undo(conn, args.number)


def _change(conn: store.Connection, args: argparse.Namespace, today: date) -> None:
    """Save the change, or only build it; print what it is once that is done."""
    propose, proposed = _proposal(conn, args), []

    def noting(inputs):
        proposed.append(propose(inputs))
        return proposed[-1]

    if args.dry_run:
        found, head = preview(conn, noting, today=today), "dry run, nothing written"
    else:
        built, saved = apply_change(conn, noting, today=today, only_if_different=False)
        found, head = difference(built), f"change {saved.seq}"
    print(f"{head}: {proposed[-1].kind} {one_line(proposed[-1].key)}")
    print(f"ledger entries that change: {found.entries}, months: {', '.join(found.months) or 'none'}")


def run(conn: store.Connection, args: argparse.Namespace, *, today: date) -> int:
    if args.action == "list":
        _list(conn, args)
    elif args.action == "log":
        _log(conn, args)
    else:
        _change(conn, args, today)
    return 0
