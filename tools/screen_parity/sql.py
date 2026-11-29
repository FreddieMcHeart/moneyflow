"""SQL for the parity tool: the Metabase cards as stored in the repo, and queries that use no core code."""

import json
import re
from pathlib import Path

DASHBOARDS = Path(__file__).parents[2] / "deploy" / "metabase" / "dashboards"
_TAG = re.compile(r"\{\{(\w+)\}\}")
_OPTIONAL = re.compile(r"\[\[(.*?)\]\]", re.S)


def load_cards(directory: Path = DASHBOARDS) -> dict[str, str]:
    """Card name -> SQL, for every card that has SQL (a pivot card is a view of its source card)."""
    cards: dict[str, str] = {}
    for path in sorted(directory.glob("*.json")):
        for card in json.loads(path.read_text())["cards"]:
            if "sql" in card:
                cards[card["name"]] = card["sql"]
    return cards


def bind(sql: str, params: dict) -> tuple[str, dict]:
    """`{{tag}}` becomes a psycopg parameter; a `[[ ... ]]` clause stays only when every tag in it is bound."""

    def optional(match: re.Match) -> str:
        tags = _TAG.findall(match.group(1))
        return match.group(1) if all(params.get(t) is not None for t in tags) else ""

    text = _OPTIONAL.sub(optional, sql)
    used = {tag: params[tag] for tag in _TAG.findall(text)}
    if used:
        text = text.replace("%", "%%")
    return _TAG.sub(lambda m: f"%({m.group(1)})s", text), used


def _view(view: str) -> tuple[str, str]:
    return ("amount_uah", "") if view == "ALL" else ("amount", "and currency = %(view)s")


def spent(view: str) -> str:
    col, cond = _view(view)
    return (f"select category, coalesce(subcategory, ''), -sum({col}), count(*) from ledger_entries "
            "where budget_month = %(month)s and status = 'kept' and direction <> 'income' and category is not null "
            f"{cond} group by 1, 2")


def income(view: str) -> str:
    col, cond = _view(view)
    return (f"select coalesce(sum({col}), 0), count(*) from ledger_entries where budget_month = %(month)s "
            f"and direction = 'income' and status in ('kept', 'unresolved') {cond}")


def plan(view: str) -> str:
    if view == "ALL":
        value = ("case when currency = 'UAH' then amount else floor(amount * (select rate from fx_rates "
                 "where kind = 'official' and date = %(day)s order by id limit 1) * 100) / 100 end")
        cond = ""
    else:
        value, cond = "amount", "and currency = %(view)s"
    return (f"select category, coalesce(subcategory, ''), sum({value}) from plan_lines "
            f"where budget_month = %(month)s {cond} group by 1, 2")


def groups(view: str) -> str:
    col, cond = _view(view)
    return (f"select category, coalesce(subcategory, ''), count(*), "
            f"-coalesce(sum(case when direction <> 'income' and category is not null then {col} end), 0) "
            f"from ledger_entries where budget_month = %(month)s and status = 'kept' {cond} group by 1, 2")


def kept_ids(view: str) -> str:
    _, cond = _view(view)
    return f"select transaction_id, part from ledger_entries where budget_month = %(month)s and status = 'kept' {cond}"


REVIEW_IDS = "select transaction_id, part from ledger_entries where budget_month = %(month)s and status = 'unresolved'"
CYCLES = "select budget_month, cycle_start, cycle_open from month_summaries where currency = 'UAH' order by budget_month"
PLAN_MONTHS = "select distinct budget_month from plan_lines order by 1"
