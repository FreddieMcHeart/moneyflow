"""Compare the two stores through the MCP tools: every tool with a grid of arguments against both."""

import sys
from collections.abc import Callable, Sequence
from typing import NamedTuple

TOOL_NAMES = ("spending", "category_totals", "month_summary", "find_transactions")


class Outcome(NamedTuple):
    calls: int
    different: list[tuple[str, int]]


def build_grid(ledger, transactions) -> dict[str, list[tuple]]:
    raise NotImplementedError


def run(pg_url: str, mongo_url: str, grid: dict[str, list[tuple]], tools: dict[str, Callable] | None = None) -> Outcome:
    raise NotImplementedError


def main(argv: Sequence[str] | None = None) -> int:
    raise NotImplementedError


if __name__ == "__main__":
    sys.exit(main())
