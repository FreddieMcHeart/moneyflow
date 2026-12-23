"""python -m tools.adopt_overrides --db URL"""

import argparse
import os

from moneyflow.storage import store
from tools.rebuild_after import rebuild_or_exit


def run(conn: store.Connection) -> int:
    adopted = store.adopt_imported_overrides(conn)
    print(f"adopted {adopted}")
    return adopted


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.adopt_overrides")
    parser.add_argument("--db", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.db:
        parser.error("--db or MONEYFLOW_DATABASE_URL is required")
    with store.connect(args.db) as conn:
        run(conn)
        rebuild_or_exit(conn, "adopt_overrides")


if __name__ == "__main__":
    main()
