"""Card SQL loader and the tool's own SQL over ledger_entries and plan_lines (spec 5.1)."""

import re
from pathlib import Path

DASHBOARDS = Path(__file__).parents[2] / "deploy" / "metabase" / "dashboards"
_TAG = re.compile(r"\{\{(\w+)\}\}")
_OPTIONAL = re.compile(r"\[\[(.*?)\]\]", re.S)


def load_cards(directory: Path = DASHBOARDS) -> dict[str, str]:
    return {}


def bind(sql: str, params: dict) -> tuple[str, dict]:
    return "", {}


def spent(view: str) -> str:
    return ""


def income(view: str) -> str:
    return ""


def plan(view: str) -> str:
    return ""


def groups(view: str) -> str:
    return ""


def kept_ids(view: str) -> str:
    return ""


REVIEW_IDS = "select transaction_id, part from ledger_entries where budget_month = %(month)s and status = 'unresolved'"
CYCLES = "select budget_month, cycle_start, cycle_open from month_summaries where currency = 'UAH' order by budget_month"
PLAN_MONTHS = "select distinct budget_month from plan_lines order by 1"
