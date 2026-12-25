"""python -m tools.month_totals dump|compare FILE --db URL: month summaries and ledger entries."""

import argparse
import json
import os
import sys
from pathlib import Path

from moneyflow.storage import store
from tools.signed_in import one_line_sign_in


_COMPARED = ("income", "total_actual", "cycle_start", "cycle_end")
_LEDGER_COMPARED = (
    "status", "reason", "category", "subcategory", "direction", "amount", "currency", "budget_month", "account_id",
)


def _rows(conn: store.Connection) -> dict[str, str]:
    """budget_month|currency -> the compared summary fields, and ledger:transaction_id#part -> the compared entry fields."""
    rows = {
        f"{doc['budget_month']}|{doc['currency']}": json.dumps({f: doc[f] for f in _COMPARED}, sort_keys=True, default=str)
        for doc in store.month_summary_docs(conn)
    }
    rows |= {
        f"ledger:{doc['transaction_id']}#{doc['part']}": json.dumps(
            {f: doc.get(f) for f in _LEDGER_COMPARED}, sort_keys=True, default=str
        )
        for doc in store.ledger_entry_docs(conn)
    }
    return rows


def dump(conn: store.Connection, path: Path) -> int:
    rows = _rows(conn)
    path.write_text("".join(f"{key}\t{rows[key]}\n" for key in sorted(rows)))
    return len(rows)


def compare(conn: store.Connection, path: Path) -> list[str]:
    saved = dict(line.split("\t", 1) for line in path.read_text().splitlines() if line)
    now = _rows(conn)
    lines = []
    for key in sorted(saved.keys() | now.keys()):
        name = key
        if key not in now:
            lines.append(f"missing in store: {name} (file has {saved[key]})")
        elif key not in saved:
            lines.append(f"missing in file: {name} (store has {now[key]})")
        elif saved[key] != now[key]:
            lines.append(f"changed: {name} file {saved[key]} store {now[key]}")
    return lines


@one_line_sign_in
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.month_totals")
    parser.add_argument("action", choices=("dump", "compare"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--db", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    with store.connect(args.db) as conn:
        if args.action == "dump":
            print(f"dumped {dump(conn, args.file)}")
            return
        lines = compare(conn, args.file)
    for line in lines:
        print(line)
    print(f"{len(lines)} differences")
    sys.exit(1 if lines else 0)


if __name__ == "__main__":
    main()
