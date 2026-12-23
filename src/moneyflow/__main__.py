"""Command line: `python -m moneyflow serve --db URL [--host H] [--port N]`, `python -m moneyflow rebuild --db URL`,
`python -m moneyflow migrate --db URL`, `python -m moneyflow mcp --db URL`.

`serve` is the only way to start the app. It reads MONEYFLOW_AUTH (`local` or `iap`) and, for `iap`,
MONEYFLOW_IAP_AUDIENCE and MONEYFLOW_PEOPLE; a wrong setting is one line on stderr and exit 2."""

import argparse
import os
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import date

from moneyflow.api.gate import Local, gate_from_env
from moneyflow.core.model import BuildRefused
from moneyflow.services.change import Busy
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store


_THIS_COMPUTER = ("127.0.0.1", "::1", "localhost")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="moneyflow")
    sub = parser.add_subparsers(dest="command", required=True)
    default = os.environ.get("MONEYFLOW_DATABASE_URL")
    sub.add_parser("rebuild", help="rebuild the stored ledger").add_argument("--db", default=default)
    sub.add_parser("migrate", help="create the schema or indexes of the store").add_argument("--db", default=default)
    sub.add_parser("mcp", help="serve the read-only MCP tools over stdio").add_argument("--db", default=default)
    serve = sub.add_parser("serve", help="serve the app")
    serve.add_argument("--db", default=default)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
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
    try:
        with store.connect(args.db) as conn:
            ledger = rebuild(conn, today=date.today())
    except BuildRefused as refusal:
        print(f"refused: {refusal.reason}, transaction {refusal.transaction_id}", file=sys.stderr)
        return 1
    except Busy as busy:
        print(busy, file=sys.stderr)
        return 1
    counts = Counter(e.status for e in ledger)
    print(f"kept {counts['kept']}, unresolved {counts['unresolved']}, excluded {counts['excluded']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
