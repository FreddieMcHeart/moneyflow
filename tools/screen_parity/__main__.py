"""python -m tools.screen_parity [--database-url URL] [--month M] [--compare-url URL]

Compares the screen numbers (services.screens) with SQL over the same Postgres database: the Metabase card SQL and
the tool's own SQL. Prints counts only, never an amount, an id or a name.
"""

import argparse
import os
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from moneyflow.core import screens
from moneyflow.services import screens as service
from moneyflow.storage import db, store
from tools.screen_parity import sql

Z = Decimal(0)
_CENTS, _TENTH = Decimal("0.01"), Decimal("0.1")
_VIEWS = ("UAH", "USD", "ALL")
_NATIVE = ("UAH", "USD")
_TOP = 5


@dataclass(frozen=True)
class Line:
    check: str
    month: str
    view: str
    compared: int
    differ: int
    info: bool = False


@dataclass
class Context:
    conn: object
    data: screens.Data
    cards: dict[str, str]
    cycles: list[dict]
    month: str | None
    memo: dict = field(default_factory=dict)

    @property
    def all_months(self) -> list[str]:
        return [c["budget_month"] for c in self.cycles]

    @property
    def months(self) -> list[str]:
        return [m for m in self.all_months if self.month in (None, m)]

    @property
    def open_months(self) -> set[str]:
        return {c["budget_month"] for c in self.cycles if c["cycle_open"]}

    @property
    def open_month(self) -> str | None:
        return next((c["budget_month"] for c in self.cycles if c["cycle_open"]), None)

    @property
    def boundary(self) -> str:
        """The card's cut between 'this cycle', history and plan ahead: the open month, else the newest month."""
        return self.open_month or max(self.all_months, default="")

    def start(self, month: str) -> date:
        return next(c["cycle_start"] for c in self.cycles if c["budget_month"] == month)

    def cached(self, key: tuple, build: Callable[[], object]):
        if key not in self.memo:
            self.memo[key] = build()
        return self.memo[key]

    def months_screen(self, view: str) -> screens.MonthsScreen:
        return self.cached(("months", view), lambda: screens.months_screen(self.data, view))

    def cycle(self, month: str, view: str) -> screens.CycleScreen:
        return self.cached(("cycle", month, view), lambda: screens.cycle_screen(self.data, month, view))

    def transactions(self, month: str, view: str) -> screens.TransactionsScreen:
        return self.cached(
            ("tx", month, view), lambda: screens.transactions_screen(self.data, month, view, None, None))

    def rows(self, text: str, month: str) -> list[dict]:
        return self.conn.execute(text, {"month": month, "rate_day": self.start(month)}).fetchall()

    def card(self, name: str) -> list[dict]:
        text, params = sql.bind(self.cards[name], {})
        return self.conn.execute(text, params or None).fetchall()


# ---------------------------------------------------------------- comparing


def _num(value) -> Decimal:
    return Z if value is None else Decimal(value)


def _tenth(value: Decimal) -> Decimal:
    return value.quantize(_TENTH, rounding=ROUND_HALF_UP)


def _nonzero(cells: dict) -> dict:
    return {key: values for key, values in cells.items() if any(values)}


def _cells_line(check: str, month: str, view: str, left: dict, right: dict, info: bool = False) -> Line:
    left, right = _nonzero(left), _nonzero(right)
    keys = left.keys() | right.keys()
    return Line(check, month, view, len(keys), sum(left.get(k) != right.get(k) for k in keys), info)


def _values_line(check: str, month: str, view: str, left: tuple, right: tuple, info: bool = False) -> Line:
    return Line(check, month, view, len(left), sum(a != b for a, b in zip(left, right, strict=True)), info)


def _rows_line(check: str, month: str, view: str, left: Counter, right: Counter) -> Line:
    both = (left | right).total()
    return Line(check, month, view, both, (left - right).total() + (right - left).total())


def _sub(value: str | None) -> str | None:
    return value or None


# ---------------------------------------------------------------- the tool's own SQL


def _own_spent(ctx: Context, month: str, view: str) -> Line:
    cycle = ctx.cycle(month, view)
    row = ctx.rows(sql.spent(view), month)[0]
    return _values_line("sql.spent", month, view, (cycle.stats.spent, sum(c.count for c in cycle.categories)),
                        (_num(row["spent"]), row["n"]))


def _own_balance(ctx: Context, month: str, view: str) -> Line:
    overview = next(r for r in ctx.months_screen(view).overview if r.month == month)
    income = ctx.rows(sql.income(view), month)[0]
    spent = ctx.rows(sql.spent(view), month)[0]
    return _values_line(
        "sql.balance", month, view, (ctx.cycle(month, view).stats.income, income["n"], overview.balance),
        (_num(income["income"]), income["n"], _num(income["income"]) - _num(spent["spent"])))


def _own_cells(ctx: Context, month: str, view: str) -> dict[tuple, tuple]:
    spent = {(r["category"], r["subcategory"]): (_num(r["spent"]), r["n"]) for r in ctx.rows(sql.groups(view), month)}
    plan = {(r["category"], r["subcategory"]): _num(r["plan"]) for r in ctx.rows(sql.plan(view), month)}
    return {k: (spent.get(k, (Z, 0))[0], plan.get(k, Z), spent.get(k, (Z, 0))[1]) for k in spent | plan}


def _own_categories(ctx: Context, month: str, view: str) -> Line:
    shown = screens.categories_screen(ctx.data, month, view)
    left = {(c.category, s.subcategory): (s.spent, s.plan, s.count) for c in shown.categories for s in c.subcategories}
    return _cells_line("sql.categories", month, view, left, _own_cells(ctx, month, view))


def _name_key(name: str | None) -> tuple[bool, str]:
    return (name is not None, name or "")


def _own_coming_up(ctx: Context, month: str, view: str) -> Line:
    plan = {(r["category"], r["subcategory"]) for r in ctx.rows(sql.plan(view), month)}
    cells = _own_cells(ctx, month, view)
    ahead = sorted(((k, cells[k][1], cells[k][0]) for k in plan if cells[k][1] - cells[k][0] > 0),
                   key=lambda i: (cells[i[0]][0] - cells[i[0]][1], i[0][0], _name_key(i[0][1])))
    right = {k: (p, s, p - s, rank) for rank, (k, p, s) in enumerate(ahead[:_TOP])}
    left = {(c.category, c.subcategory): (c.plan, c.spent, c.left, rank)
            for rank, c in enumerate(ctx.cycle(month, view).coming_up)}
    return _cells_line("sql.coming_up", month, view, left, right)


def _own_transactions(ctx: Context, month: str, view: str) -> Line:
    shown = {(r.transaction_id, r.part): (1,) for g in ctx.transactions(month, view).groups for r in g.rows}
    kept = {(r["transaction_id"], r["part"]): (1,) for r in ctx.rows(sql.kept_ids(view), month)}
    return _cells_line("sql.transactions", month, view, shown, kept)


def _own_review(ctx: Context, month: str) -> Line:
    shown = {(r.transaction_id, r.part): (1,) for r in ctx.transactions(month, "ALL").to_review}
    stored = {(r["transaction_id"], r["part"]): (1,) for r in ctx.rows(sql.REVIEW_IDS, month)}
    return _cells_line("sql.to_review", month, "ALL", shown, stored)


_OWN = (_own_spent, _own_balance, _own_categories, _own_coming_up, _own_transactions)


def _own_lines(ctx: Context) -> list[Line]:
    lines = [check(ctx, month, view) for month in ctx.months for view in _VIEWS for check in _OWN]
    return lines + [_own_review(ctx, month) for month in ctx.months]


# ---------------------------------------------------------------- the Metabase cards


def _plan_vs_actual(ctx: Context) -> list[Line]:
    month = ctx.open_month
    if month is None or month not in ctx.months:
        return []
    right = {r["Category"]: (_num(r["Plan"]), _num(r["Actual"])) for r in ctx.card("Plan vs Actual")}
    left = {c.category: (c.plan, c.spent) for c in ctx.cycle(month, "UAH").categories}
    return [_cells_line("card.plan_vs_actual", month, "UAH", left, right)]


def _slices(spent: dict[str, Decimal]) -> dict[str, tuple]:
    ranked = sorted(((c, s) for c, s in spent.items() if s > 0), key=lambda i: (-i[1], i[0]))
    rest = ranked[_TOP:]
    return {c: (s,) for c, s in ranked[:_TOP]} | ({"Other": (sum((s for _, s in rest), Z),)} if rest else {})


def _where_money_went(ctx: Context) -> list[Line]:
    month = ctx.open_month
    if month is None or month not in ctx.months:
        return []
    card = _slices({r["Category"]: _num(r["Actual"]) for r in ctx.card("Where the money went")})
    pie = {s.label: (s.spent,) for s in ctx.cycle(month, "UAH").pie}
    return [_cells_line("card.where_money_went", month, "UAH", pie, card)]


def _this_cycle_rows(ctx: Context) -> list[Line]:
    month = ctx.open_month
    if month is None or month not in ctx.months:
        return []
    right = {(r["Category"], _sub(r["Subcategory"]), r["Currency"]): (_num(r["Plan"]), _num(r["Actual"]))
             for r in ctx.card("This cycle (rows)")}
    left = {(c.category, s.subcategory, view): (s.plan, s.spent)
            for view in _NATIVE for c in ctx.cycle(month, view).categories for s in c.subcategories}
    return [_cells_line("card.this_cycle_rows", month, "ALL", left, right)]


def _tx_key(row) -> tuple:
    return (row.date, row.description, row.account, row.category, row.subcategory, row.amount, row.currency)


def _transactions_rows(ctx: Context) -> list[Line]:
    cards = ctx.card("Transactions (rows)")
    lines = []
    for month in ctx.months:
        right = Counter((r["Date"], r["Description"], r["Account"], r["Category"], _sub(r["Subcategory"]),
                         _num(r["Amount"]), r["Currency"]) for r in cards if r["Month"] == month)
        left = Counter(_tx_key(r) for g in ctx.transactions(month, "ALL").groups for r in g.rows)
        lines.append(_rows_line("card.transactions_rows", month, "ALL", left, right))
    return lines


def _mcc(value) -> str | None:
    return None if value is None else str(value)


def _to_review(ctx: Context) -> list[Line]:
    if ctx.month is not None:  # the card has no month column to filter on
        return []
    right = Counter((r["Date"], r["Description"], _num(r["Amount"]), r["Currency"], r["Account"], _mcc(r["MCC"]),
                     r["Category"], _sub(r["Subcategory"])) for r in ctx.card("To review"))
    left = Counter((r.date, r.description, r.amount, r.currency, r.account, r.mcc, r.category, r.subcategory)
                   for m in ctx.all_months for r in ctx.transactions(m, "ALL").to_review)
    return [_rows_line("card.to_review", "all", "ALL", left, right)]


def _plan_ahead(ctx: Context) -> list[Line]:
    wanted = lambda m: m > ctx.boundary and ctx.month in (None, m)  # noqa: E731
    right = {(r["Month"], r["Category"], _sub(r["Subcategory"]), r["Currency"]): (_num(r["Plan"]),)
             for r in ctx.card("Plan ahead") if wanted(r["Month"])}
    left = {(cell.month, c.category, s.subcategory, view): (cell.amount,)
            for view in _NATIVE for c in service_plan(ctx, view).categories
            for s in c.subcategories for cell in s.cells if wanted(cell.month)}
    return [_cells_line("card.plan_ahead", "all", "ALL", left, right)]


def service_plan(ctx: Context, view: str) -> screens.PlanScreen:
    return ctx.cached(("plan", view), lambda: screens.plan_screen(ctx.data, view))


def _history(ctx: Context) -> list[Line]:
    closed = {m for m in ctx.months if m not in ctx.open_months and m <= ctx.boundary}
    right: dict[tuple, tuple] = {}
    for r in ctx.card("History by month (rows)"):
        key = (r["Month"], r["Category"], r["Currency"])
        before = right.get(key, (Z, Z))
        right[key] = (before[0] + _num(r["Plan"]), before[1] + _num(r["Actual"]))
    lines = []
    for month in sorted(closed):
        for view in _NATIVE:
            left = {(month, row.category, view): (cell.plan, cell.spent)
                    for row in ctx.months_screen(view).history.rows for cell in row.cells if cell.month == month}
            part = {k: v for k, v in right.items() if k[0] == month and k[2] == view}
            lines.append(_cells_line("card.history_rows", month, view, left, part))
    return lines


def _overview_rows(ctx: Context) -> dict[str, dict]:
    return {r["Month"]: r for r in ctx.card("Overview")}


def _overview_month(ctx: Context, month: str, card: dict | None) -> list[Line]:
    income = ctx.cycle(month, "ALL").stats.income
    row = next(r for r in ctx.months_screen("ALL").overview if r.month == month)
    plan = next(r for r in ctx.months_screen("UAH").overview if r.month == month).plan
    missing = card is None
    seen = lambda name: None if missing else _num(card[name])  # noqa: E731
    spent = _tenth(row.spent)
    return [
        _values_line("card.overview.income", month, "ALL", (_tenth(income),), (seen("Income ₴"),)),
        _values_line("card.overview.plan", month, "UAH", (plan,), (seen("Total plan ₴"),)),
        _values_line("card.overview.spent_balance", month, "ALL", (spent, _tenth(income) - spent),
                     (seen("Spent ₴"), seen("Balance ₴")), info=True),
    ]


def _overview(ctx: Context) -> list[Line]:
    cards = _overview_rows(ctx)
    return [line for month in ctx.months for line in _overview_month(ctx, month, cards.get(month))]


_CARDS = (_plan_vs_actual, _where_money_went, _this_cycle_rows, _transactions_rows, _to_review, _plan_ahead,
          _history, _overview)


def _card_lines(ctx: Context) -> list[Line]:
    return [line for check in _CARDS for line in check(ctx)]


# ---------------------------------------------------------------- run


def _stored_summaries_are_empty(conn) -> bool:
    return conn.execute("select count(*) as n from month_summaries").fetchone()["n"] == 0


def _shadow_summaries(conn, data: screens.Data, today: date) -> None:
    """A database whose month_summaries table was never filled: the cards read the summaries the screens use,
    from a session-local table that hides the stored one. Nothing is written to the database."""
    conn.execute("create temp table if not exists month_summaries (like month_summaries)")
    rows = [
        (s.budget_month, currency, s.income.get(currency, Z), s.total_actual.get(currency, Z), s.cycle_start,
         s.cycle_end, s.cycle_open, s.days_total, s.days_left, s.cash_in_hand, today)
        for s in data.summaries for currency in sorted(set(s.income) | set(s.total_actual))
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "insert into pg_temp.month_summaries (budget_month, currency, income, total_actual, cycle_start,"
            " cycle_end, cycle_open, days_total, days_left, cash_in_hand, built_for)"
            " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)


def run(conn, today: date, month: str | None = None, cards: dict[str, str] | None = None) -> list[Line]:
    data = service.load(conn, today=today)
    if _stored_summaries_are_empty(conn):
        _shadow_summaries(conn, data, today)
    ctx = Context(conn, data, sql.load_cards() if cards is None else cards, conn.execute(sql.CYCLES).fetchall(), month)
    return [line for line in [*_own_lines(ctx), *_card_lines(ctx)] if line.compared]


def _format(line: Line) -> str:
    text = f"{line.check} {line.month} {line.view}: {line.compared} compared, {line.differ} differ"
    return text + (" (info)" if line.info else "")


def _outcome(call: Callable[[], object]) -> object:
    try:
        return call()
    except Exception as error:  # a refusal on both stores is a match; a refusal on one is a difference
        return ("raised", type(error).__name__, str(error))


def compare_stores(left, right, today: date) -> dict[str, list[int]]:
    """Every `services.screens` function on both stores, per budget month and view; `{screen: [compared, differ]}`."""
    result: dict[str, list[int]] = {}

    def check(name: str, fn: Callable, **kw) -> None:
        row = result.setdefault(name, [0, 0])
        row[0] += 1
        row[1] += _outcome(lambda: fn(left, today=today, **kw)) != _outcome(lambda: fn(right, today=today, **kw))

    check("meta", service.meta)
    found: set = set()
    answered = 0
    for store in (left, right):
        try:
            found.update(service.meta(store, today=today).months)
            answered += 1
        except Exception:
            pass
    if not answered:
        result["meta"][1] += 1  # a refusal on both stores must not read as a clean run
    months = sorted(found)
    for view in _VIEWS:
        check("months", service.months, view=view)
        check("plan", service.plan, view=view)
        for month in months:
            check("cycle", service.cycle, month=month, view=view)
            check("transactions", service.transactions, month=month, view=view, category=None, text=None)
            check("categories", service.categories, month=month, view=view)
    return result


def _compare_report(counts: dict[str, list[int]]) -> int:
    for name, (compared, differ) in counts.items():
        print(f"{name}: compared {compared}, same {compared - differ}, differ {differ}")
    compared, differ = sum(c for c, _ in counts.values()), sum(d for _, d in counts.values())
    print(f"screens compared {compared}, same {compared - differ}, differ {differ}")
    return differ


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tools.screen_parity")
    parser.add_argument("--database-url", default=os.environ.get("MONEYFLOW_DATABASE_URL"))
    parser.add_argument("--month")
    parser.add_argument("--compare-url")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.database_url:
        print("no database URL: pass --database-url or set MONEYFLOW_DATABASE_URL", file=sys.stderr)
        return 2
    if args.compare_url:
        with store.connect(args.database_url) as left, store.connect(args.compare_url) as right:
            if _compare_report(compare_stores(left, right, date.today())):
                return 1
    with db.connect(args.database_url) as conn:
        lines = run(conn, date.today(), args.month)
    for line in lines:
        print(_format(line))
    return 1 if any(line.differ and not line.info for line in lines) else 0


if __name__ == "__main__":
    raise SystemExit(main())
