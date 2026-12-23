"""Command line: `python -m moneyflow rebuild --db URL`, `python -m moneyflow check --db URL`, `python -m moneyflow migrate --db URL`, `python -m moneyflow mcp --db URL`."""

import argparse
import os
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date

from moneyflow.core.model import BuildRefused
from moneyflow.services.change import Busy
from moneyflow.services.check import Difference, check
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="moneyflow")
    sub = parser.add_subparsers(dest="command", required=True)
    default = os.environ.get("MONEYFLOW_DATABASE_URL")
    sub.add_parser("rebuild", help="rebuild the stored ledger").add_argument("--db", default=default)
    sub.add_parser("check", help="compare the stored results with the source data").add_argument("--db", default=default)
    sub.add_parser("migrate", help="create the schema or indexes of the store").add_argument("--db", default=default)
    sub.add_parser("mcp", help="serve the read-only MCP tools over stdio").add_argument("--db", default=default)
    return parser


def _rebuild(conn: store.Connection) -> int:
    counts = Counter(e.status for e in rebuild(conn, today=date.today()))
    print(f"kept {counts['kept']}, unresolved {counts['unresolved']}, excluded {counts['excluded']}")
    return 0


def _print_difference(name: str, found: Difference) -> None:
    print(f"{name}: missing {len(found.missing)}, extra {len(found.extra)}, different {len(found.changed)}")
    for i in found.missing:
        print(f"  missing {i}")
    for i in found.extra:
        print(f"  extra {i}")
    for i, fields in found.changed.items():
        print(f"  {i}: {', '.join(fields)}")


def _check(conn: store.Connection) -> int:
    differences = check(conn, today=date.today())
    for name, found in differences.items():
        _print_difference(name, found)
    return int(any(found.missing or found.extra or found.changed for found in differences.values()))


def _build(command: Callable[[store.Connection], int], url: str) -> int:
    """Run a command that builds the ledger; a refused build and a busy database are exit 1 with the reason."""
    try:
        with store.connect(url) as conn:
            return command(conn)
    except BuildRefused as refusal:
        print(f"refused: {refusal.reason}, transaction {refusal.transaction_id}", file=sys.stderr)
    except Busy as busy:
        print(busy, file=sys.stderr)
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    if args.command == "migrate":
        store.migrate(args.db)
        print("migrated")
        return 0
    if args.command == "mcp":
        from moneyflow.api.mcp_server import create_server

        create_server(args.db).run(transport="stdio")
        return 0
    return _build(_check if args.command == "check" else _rebuild, args.db)


if __name__ == "__main__":
    sys.exit(main())
