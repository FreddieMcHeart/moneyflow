"""Card SQL loader and the tool's own SQL over ledger_entries and plan_lines (spec 5.1)."""

import json
import re
from pathlib import Path

DASHBOARDS = Path(__file__).parents[2] / "deploy" / "metabase" / "dashboards"
_TAG = re.compile(r"\{\{(\w+)\}\}")
_OPTIONAL = re.compile(r"\[\[(.*?)\]\]", re.S)

# A view is a currency or ALL. Only these three strings ever reach the SQL text.
_VALUE = {"UAH": "amount", "USD": "amount", "ALL": "amount_uah"}
_CURRENCY = {"UAH": " and currency = 'UAH'", "USD": " and currency = 'USD'", "ALL": ""}
_RATE = (
    "(select rate from fx_rates where kind = 'official' and date = %(rate_day)s order by id limit 1)"
)


def load_cards(directory: Path = DASHBOARDS) -> dict[str, str]:
    """Card name to SQL for every card that has SQL; pivots are views of their source and are left out."""
    cards: dict[str, str] = {}
    for path in sorted(directory.glob("*.json")):
        for card in json.loads(path.read_text())["cards"]:
            if "sql" in card:
                cards[card["name"]] = card["sql"]
    return cards


def _keep_block(block: re.Match[str], params: dict) -> str:
    return block[1] if set(_TAG.findall(block[1])) <= params.keys() else ""


def bind(sql: str, params: dict) -> tuple[str, dict]:
    """Metabase tags become psycopg named parameters; an optional block with an unbound tag is dropped."""
    text = _OPTIONAL.sub(lambda block: _keep_block(block, params), sql)
    used = {tag: params[tag] for tag in _TAG.findall(text) if tag in params}
    return _TAG.sub(lambda tag: f"%({tag[1]})s", text), used


def spent(view: str) -> str:
    return (
        f"select coalesce(sum(-{_VALUE[view]}), 0) as spent, count(*) as n from ledger_entries"
        " where budget_month = %(month)s and status = 'kept' and direction <> 'income' and category is not null"
        + _CURRENCY[view]
    )


def income(view: str) -> str:
    return (
        f"select coalesce(sum({_VALUE[view]}), 0) as income, count(*) as n from ledger_entries"
        " where budget_month = %(month)s and status in ('kept', 'unresolved') and direction = 'income'"
        + _CURRENCY[view]
    )


def plan(view: str) -> str:
    converted = (
        f"case when currency = 'UAH' then amount else floor(amount * {_RATE} * 100) / 100 end"
        if view == "ALL" else "amount"
    )
    return (
        f"select category, nullif(subcategory, '') as subcategory, sum({converted}) as plan from plan_lines"
        " where budget_month = %(month)s" + _CURRENCY[view] + " group by 1, 2"
    )


def groups(view: str) -> str:
    return (
        f"select category, nullif(subcategory, '') as subcategory, sum(-{_VALUE[view]}) as spent, count(*) as n"
        " from ledger_entries where budget_month = %(month)s and status = 'kept' and direction <> 'income'"
        " and category is not null" + _CURRENCY[view] + " group by 1, 2"
    )


def kept_ids(view: str) -> str:
    return (
        "select transaction_id, part from ledger_entries where budget_month = %(month)s and status = 'kept'"
        + _CURRENCY[view]
    )


REVIEW_IDS = "select transaction_id, part from ledger_entries where budget_month = %(month)s and status = 'unresolved'"
CYCLES = "select budget_month, cycle_start, cycle_open from month_summaries where currency = 'UAH' order by budget_month"
PLAN_MONTHS = "select distinct budget_month from plan_lines order by 1"
