"""Compare the two stores through the MCP tools: every tool with a grid of arguments against both.

Output is counts and (tool, index) pairs only: never a value, a URL, a needle or an id.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import date
from itertools import product
from typing import NamedTuple

from moneyflow.api import mcp_server
from moneyflow.storage import store

TOOL_NAMES = ("spending", "category_totals", "month_summary", "find_transactions")
_LIMITS = (20, 500)
_NEEDLES = 3


class Outcome(NamedTuple):
    calls: int
    different: list[tuple[str, int]]


def _needles(transactions) -> list[str]:
    tokens = {t.description.split()[0] for t in transactions if t.description.strip()}
    return sorted(tokens)[:_NEEDLES]


def _month_grid(entries, needles: list[str], accounts: list[str]) -> dict[str, list[tuple]]:
    month = entries[0].budget_month
    first, last = (f(e.date for e in entries).isoformat() for f in (min, max))
    categories = sorted({e.category for e in entries if e.category is not None})
    return {
        "month_summary": [(month,)],
        "category_totals": [(None, None, month), (first, last, None)],
        "spending": [(c, first, last) for c in categories],
        "find_transactions": [
            (first, last, text, account, limit)
            for text, account, limit in product((None, *needles), (None, accounts[0]), _LIMITS)
        ],
    }


def build_grid(ledger, transactions) -> dict[str, list[tuple]]:
    """Tool name to its argument tuples (after the database URL); rows without a budget month are ignored."""
    grid: dict[str, list[tuple]] = {name: [] for name in TOOL_NAMES}
    needles = _needles(transactions)
    accounts = sorted({e.account_id for e in ledger if e.budget_month is not None})
    months = sorted({e.budget_month for e in ledger if e.budget_month is not None})
    for month in months:
        part = _month_grid([e for e in ledger if e.budget_month == month], needles, accounts)
        for name in TOOL_NAMES:
            grid[name].extend(part[name])
    return grid


def _answer(tool: Callable, url: str, args: tuple) -> tuple[str, object]:
    try:
        return ("ok", tool(url, *args))
    except Exception as error:  # the message is never kept: it can carry data
        return ("error", type(error).__name__)


def run(pg_url: str, mongo_url: str, grid: dict[str, list[tuple]], tools: dict[str, Callable] | None = None) -> Outcome:
    """One call = the tool with both URLs and the same arguments; a difference is the pair (tool, index in its list)."""
    tools = tools or {n: getattr(mcp_server, "_tool_" + n) for n in TOOL_NAMES}
    calls, different = 0, []
    for name, arg_list in grid.items():
        for index, args in enumerate(arg_list):
            calls += 1
            if _answer(tools[name], pg_url, args) != _answer(tools[name], mongo_url, args):
                different.append((name, index))
    return Outcome(calls, different)


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="store_compare", description="Compare Postgres and MongoDB through the MCP tools")
    parser.add_argument("--pg", required=True)
    parser.add_argument("--mongo", required=True)
    args = parser.parse_args(argv)
    if not args.pg.startswith(("postgresql://", "postgres://")):
        parser.error("--pg must be a postgresql:// or postgres:// URL")
    if not args.mongo.startswith(("mongodb://", "mongodb+srv://")):
        parser.error("--mongo must be a mongodb:// or mongodb+srv:// URL")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    with store.connect(args.pg) as conn:
        ledger = store.load_ledger(conn)
        inputs = store.load_inputs(conn, today=date.today())
    outcome = run(args.pg, args.mongo, build_grid(ledger, inputs.transactions))
    print(f"calls: {outcome.calls}")
    print(f"equal: {outcome.calls - len(outcome.different)}")
    print(f"different: {len(outcome.different)}")
    for name, index in outcome.different:
        print(f"  {name} #{index}")
    return 0 if outcome.calls > 0 and not outcome.different else 1


if __name__ == "__main__":
    sys.exit(main())
