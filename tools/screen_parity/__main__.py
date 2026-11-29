"""Compare every screen number with the same number computed from the ledger by SQL. Prints counts only."""

import argparse
import os
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from psycopg.rows import tuple_row

from moneyflow.core.model import BuildRefused
from moneyflow.services import screens
from moneyflow.storage import db
from tools.screen_parity import sql

Z = Decimal(0)
_CENTS, _TENTH = Decimal("0.01"), Decimal("0.1")
_VIEWS = ("UAH", "USD", "ALL")


@dataclass(frozen=True)
class Line:
    check: str
    month: str
    view: str
    compared: int
    differ: int
    info: bool = False

    def __str__(self) -> str:
        return f"{self.check} {self.month} {self.view}: {self.compared} compared, {self.differ} differ" + (
            " (info)" if self.info else "")


def _m(value, step: Decimal = _CENTS) -> Decimal:
    return Decimal(value).quantize(step, rounding=ROUND_HALF_UP)


def _sub(value) -> str | None:
    return value or None


def _compare(a: dict, b: dict, zero) -> tuple[int, int]:
    keys = a.keys() | b.keys()
    return len(keys), sum(1 for k in keys if a.get(k, zero) != b.get(k, zero))


def _counts(items) -> dict:
    return dict(Counter(items))


def _q(conn, text: str, **args) -> list[tuple]:
    return conn.cursor(row_factory=tuple_row).execute(text, args or None).fetchall()


def _card(conn, cards: dict[str, str], name: str) -> list[tuple]:
    text, used = sql.bind(cards[name], {})
    return _q(conn, text, **used)


def _cycle_map(sub_lines) -> dict:
    return {key: (_m(p), _m(s), n) for key, (p, s, n) in sub_lines}


def _tx_ids(rows) -> dict:
    return {(r.transaction_id, r.part): 1 for r in rows}


def _independent(conn, today, month: str, view: str, day, cache: dict) -> list[Line]:
    args = {"month": month, "view": view, "day": day}
    cyc = screens.cycle(conn, today=today, month=month, view=view)
    cats = screens.categories(conn, today=today, month=month, view=view)
    txs = screens.transactions(conn, today=today, month=month, view=view, category=None, text=None)
    cache[(month, view)] = txs
    spent = {(c, _sub(s)): (_m(t), n) for c, s, t, n in _q(conn, sql.spent(view), **args)}
    planned = {(c, _sub(s)): _m(a) for c, s, a in _q(conn, sql.plan(view), **args)}
    ((income, income_n),) = _q(conn, sql.income(view), **args)
    mine = {k: (planned.get(k, Z), spent.get(k, (Z, 0))[0], spent.get(k, (Z, 0))[1]) for k in planned.keys() | spent.keys()}
    plan_total, spent_total = sum(planned.values(), Z), sum((v[0] for v in spent.values()), Z)
    stats = {"income": _m(income), "income_count": income_n, "plan": plan_total, "spent": spent_total,
             "left": plan_total - spent_total}
    core_stats = {"income": _m(cyc.stats.income), "income_count": cyc.stats.income_count, "plan": _m(cyc.stats.plan),
                  "spent": _m(cyc.stats.spent), "left": _m(cyc.stats.left)}
    zero3 = (Z, Z, 0)
    in_cycle = _cycle_map(((c.category, s.subcategory), (s.plan, s.spent, s.count))
                          for c in cyc.categories for s in c.subcategories)
    in_cats = _cycle_map(((c.category, s.subcategory), (s.plan, s.spent, s.count))
                         for c in cats.categories for s in c.subcategories)
    group_sql = {(c, _sub(s)): (n, _m(t)) for c, s, n, t in _q(conn, sql.groups(view), **args)}
    group_core = {(g.category, g.subcategory): (g.count, _m(g.total)) for g in txs.groups}
    kept = {(t, p): 1 for t, p in _q(conn, sql.kept_ids(view), **args)}
    review = {(t, p): 1 for t, p in _q(conn, sql.REVIEW_IDS, **args)}
    return [
        Line("cycle.stats", month, view, *_compare(stats, core_stats, None)),
        Line("cycle.categories", month, view, *_compare(mine, in_cycle, zero3)),
        Line("categories", month, view, *_compare(mine, in_cats, zero3)),
        Line("transactions.groups", month, view, *_compare(group_sql, group_core, (0, Z))),
        Line("transactions.rows", month, view, *_compare(kept, _tx_ids(r for g in txs.groups for r in g.rows), 0)),
        Line("transactions.to_review", month, view, *_compare(review, _tx_ids(txs.to_review), 0)),
    ]


def _overview(conn, today, month: str, view: str, day, row) -> Line:
    args = {"month": month, "view": view, "day": day}
    ((income, _),) = _q(conn, sql.income(view), **args)
    plan = sum((_m(a) for _, _, a in _q(conn, sql.plan(view), **args)), Z)
    spent = sum((_m(t) for _, _, t, _ in _q(conn, sql.spent(view), **args)), Z)
    mine = {"income": _m(income), "plan": plan, "spent": spent, "balance": _m(income) - spent}
    core = {"income": _m(row.income), "plan": _m(row.plan), "spent": _m(row.spent), "balance": _m(row.balance)}
    return Line("months.overview", month, view, *_compare(mine, core, None))


def _plan_check(conn, today, view: str, months: list[str], day) -> Line:
    screen = screens.plan(conn, today=today, view=view)
    mine: dict = {}
    for month in months:
        total = Z
        for c, s, a in _q(conn, sql.plan(view), month=month, view=view, day=day):
            mine[(month, c, _sub(s))] = _m(a)
            total += _m(a)
        mine[(month, "", "total")] = total
    core = {(cell.month, c.category, s.subcategory): _m(cell.amount)
            for c in screen.categories for s in c.subcategories for cell in s.cells}
    core.update({(cell.month, "", "total"): _m(cell.amount) for cell in screen.total})
    return Line("plan", "-", view, *_compare(mine, core, Z))


def _cards(conn, today, cards, open_month, cache: dict, months: list[str], only_open: bool = False) -> list[Line]:
    out: list[Line] = []
    if open_month is not None:
        uah = screens.cycle(conn, today=today, month=open_month, view="UAH")
        out.append(Line("card.plan_vs_actual", open_month, "UAH", *_compare(
            {c: (_m(p), _m(a)) for c, p, a in _card(conn, cards, "Plan vs Actual")},
            {c.category: (_m(c.plan), _m(c.spent)) for c in uah.categories}, (Z, Z))))
        out.append(Line("card.where_money_went", open_month, "UAH", *_compare(
            {c: _m(a) for c, a in _card(conn, cards, "Where the money went")},
            {c.category: _m(c.spent) for c in uah.categories}, Z)))
        rows = _card(conn, cards, "This cycle (rows)")
        for cur in ("UAH", "USD"):
            core = screens.cycle(conn, today=today, month=open_month, view=cur)
            out.append(Line("card.this_cycle_rows", open_month, cur, *_compare(
                {(c, _sub(s)): (_m(p or 0), _m(a or 0)) for c, s, k, p, a, _ in rows if k == cur},
                {(c.category, s.subcategory): (_m(s.plan), _m(s.spent)) for c in core.categories
                 for s in c.subcategories}, (Z, Z))))
    if only_open:
        return out
    for cur in ("UAH", "USD"):
        screen = screens.plan(conn, today=today, view=cur)
        out.append(Line("card.plan_ahead", "-", cur, *_compare(
            {(mo, c, _sub(s)): _m(p) for mo, c, s, k, p in _card(conn, cards, "Plan ahead") if k == cur},
            {(cell.month, c.category, s.subcategory): _m(cell.amount) for c in screen.categories
             for s in c.subcategories for cell in s.cells}, Z)))
    overview = {r.month: r for r in screens.months(conn, today=today, view="UAH").overview}
    # card income is income_uah across all currencies, so it is compared with the ALL view; plan is the UAH view's
    all_income = {r.month: r for r in screens.months(conn, today=today, view="ALL").overview}
    card = {mo: (inc, plan or 0, spent, bal) for mo, inc, plan, spent, bal, _, _ in _card(conn, cards, "Overview")}
    out.append(Line("card.overview", "-", "UAH", *_compare(
        {mo: (_m(i, _TENTH), _m(p)) for mo, (i, p, _, _) in card.items()},
        {mo: (_m(all_income[mo].income, _TENTH) if mo in all_income else Z, _m(r.plan)) for mo, r in overview.items()},
        (Z, Z))))
    out.append(Line("card.overview.spent_balance", "-", "UAH", *_compare(
        {mo: (_m(s, _TENTH), _m(b, _TENTH)) for mo, (_, _, s, b) in card.items()},
        {mo: (_m(r.spent, _TENTH), _m(r.balance, _TENTH)) for mo, r in overview.items()}, (Z, Z)), info=True))
    wanted = set(months)
    card_rows = _counts(
        (d.isoformat(), mo, desc or "", _m(a), cur, acc or "", c, _sub(s))
        for d, mo, desc, a, cur, acc, c, s, _ in _card(conn, cards, "Transactions (rows)")
        if mo in wanted and cur in ("UAH", "USD"))
    core_rows = _counts(
        (r.date.isoformat(), mo, r.description or "", _m(r.amount), r.currency, r.account or "", r.category,
         r.subcategory)
        for (mo, view), txs in cache.items() if view in ("UAH", "USD") for g in txs.groups for r in g.rows)
    out.append(Line("card.transactions", "-", "UAH,USD", *_compare(card_rows, core_rows, 0)))
    review_card = _counts(
        (d.isoformat(), desc or "", _m(a), cur, acc or "", None if mcc is None else str(mcc), c, _sub(s))
        for d, desc, a, cur, acc, mcc, c, s in _card(conn, cards, "To review"))
    review_core = _counts(
        (r.date.isoformat(), r.description or "", _m(r.amount), r.currency, r.account or "", r.mcc, r.category,
         r.subcategory)
        for (mo, view), txs in cache.items() if view == "UAH" for r in txs.to_review)
    out.append(Line("card.to_review", "-", "all", *_compare(review_card, review_core, 0)))
    return out


def run(conn, today: date, month: str | None = None, cards: dict[str, str] | None = None) -> list[Line]:
    cards = sql.load_cards() if cards is None else cards
    meta = screens.meta(conn, today=today)
    months = list(meta.months) if month is None else [month]
    starts, opened = {}, None
    for name, start, is_open in _q(conn, sql.CYCLES):
        starts[name] = start
        opened = name if is_open else opened
    reference = opened or (max(starts) if starts else None)
    ref_day = starts.get(reference)
    out: list[Line] = []
    cache: dict = {}
    overviews: dict = {}
    for view in _VIEWS:
        try:
            overviews[view] = {r.month: r for r in screens.months(conn, today=today, view=view).overview}
        except BuildRefused:
            out.append(Line("refused", "-", view, 1, 1))
            continue
        for name in months:
            day = starts.get(name, ref_day)
            try:
                out += _independent(conn, today, name, view, day, cache)
                out.append(_overview(conn, today, name, view, day, overviews[view][name]))
            except BuildRefused:
                out.append(Line("refused", name, view, 1, 1))
        if month is None:
            later = [m for (m,) in _q(conn, sql.PLAN_MONTHS) if reference is not None and m > reference]
            try:
                out.append(_plan_check(conn, today, view, later, ref_day))
            except BuildRefused:
                out.append(Line("refused", "plan", view, 1, 1))
    if month is None:
        out += _cards(conn, today, cards, opened, cache, months)
    elif month == opened:
        out += _cards(conn, today, cards, opened, cache, months, only_open=True)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="screen_parity", description=__doc__)
    parser.add_argument("--database-url")
    parser.add_argument("--month")
    parser.add_argument("--compare-url")
    args = parser.parse_args(argv)
    if args.compare_url:
        print("--compare-url: not implemented until MF-10/T5")
        return 2
    url = args.database_url or os.environ.get("MONEYFLOW_DATABASE_URL")
    if not url:
        print("no database URL: pass --database-url or set MONEYFLOW_DATABASE_URL")
        return 2
    with db.connect(url) as conn:
        lines = run(conn, date.today(), args.month)
    for line in lines:
        print(line)
    failed = sum(1 for line in lines if line.differ and not line.info)
    print(f"{len(lines)} checks, {failed} differ")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
