"""Command line: `python -m moneyflow serve --db URL [--host H] [--port N]`, `python -m moneyflow rebuild --db URL`,
`python -m moneyflow check --db URL`, `python -m moneyflow migrate --db URL`, `python -m moneyflow mcp --db URL`.

`serve` is the only way to start the app. It reads MONEYFLOW_AUTH (`local` or `iap`) and, for `iap`,
MONEYFLOW_IAP_AUDIENCE and MONEYFLOW_PEOPLE; a wrong setting is one line on stderr and exit 2."""

import argparse
import os
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date

from moneyflow.api.gate import Local, gate_from_env
from moneyflow.core.model import BuildRefused
from moneyflow.services.change import Busy
from moneyflow.services.check import Difference, check
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store


_THIS_COMPUTER = ("127.0.0.1", "::1", "localhost")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="moneyflow")
    sub = parser.add_subparsers(dest="command", required=True)
    default = os.environ.get("MONEYFLOW_DATABASE_URL")
    sub.add_parser("rebuild", help="rebuild the stored ledger").add_argument("--db", default=default)
    sub.add_parser("check", help="compare the stored results with the source data").add_argument("--db", default=default)
    sub.add_parser("migrate", help="create the schema or indexes of the store").add_argument("--db", default=default)
    sub.add_parser("mcp", help="serve the read-only MCP tools over stdio").add_argument("--db", default=default)
    serve = sub.add_parser("serve", help="serve the app")
    serve.add_argument("--db", default=default)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    entries = sub.add_parser("entries", help="change the entries that have no screen")
    entries.add_argument("words", nargs="*")
    entries.add_argument("--db", default=default)
    entries.add_argument("--dry-run", action="store_true")
    return parser


def _serve(db_url: str, host: str, port: int) -> int:
    try:
        gate = gate_from_env(os.environ)
        if isinstance(gate, Local) and host not in _THIS_COMPUTER:
            raise ValueError("local mode works only on this computer's own address (127.0.0.1), "
                             f"not {host}. Set MONEYFLOW_AUTH=iap to serve it elsewhere")
    except ValueError as refusal:
        print(refusal, file=sys.stderr)
        return 2
    import uvicorn

    from moneyflow.api.web import create_app

    uvicorn.run(create_app(db_url, today=lambda: date.today(), gate=gate), host=host, port=port)
    return 0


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
    if args.command == "serve":
        return _serve(args.db, args.host, args.port)
    if args.command == "migrate":
        store.migrate(args.db)
        print("migrated")
        return 0
    if args.command == "mcp":
        from moneyflow.api.mcp_server import create_server

        create_server(args.db).run(transport="stdio")
        return 0
    if args.command == "entries":
        return 0
    return _build(_check if args.command == "check" else _rebuild, args.db)


if __name__ == "__main__":
    sys.exit(main())
