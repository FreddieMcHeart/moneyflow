"""Made-up data for a new store (MF-49/T4): two invented people and eight months, the same for the same day."""

import random
from calendar import monthrange
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from moneyflow.core.model import (
    Account,
    BalanceRate,
    BankBalance,
    FxRate,
    Owner,
    PlanLine,
    Rule,
    Ruling,
    Transaction,
)
from moneyflow.services import transfers
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store


@dataclass(frozen=True)
class DemoTransfer:
    """The arguments of `transfers.record` that are data; `today` and `now` belong to the call."""

    date: date
    from_account: str
    to_account: str
    amount: Decimal
    note: str | None


@dataclass(frozen=True)
class Demo:
    imported: Mapping[str, object]  # the keyword arguments of `store.replace_imported`
    balances: tuple[BankBalance, ...]
    balance_rates: tuple[BalanceRate, ...]
    transfers: tuple[DemoTransfer, ...]


# (category, subcategory, shops, share of the rows, lowest and highest price in UAH)
_SPENDING = (
    ("Food", "Groceries", ("Green Basket", "Corner Market"), 25, 80, 900),
    ("Food", "Delivery", ("Quick Courier",), 8, 200, 700),
    ("Transport", "Fuel", ("Blue Pump",), 6, 600, 1800),
    ("Transport", "Taxi", ("Yellow Ride",), 10, 90, 350),
    ("Health", "Pharmacy", ("Mint Pharmacy",), 7, 60, 600),
    ("Cafe", "Coffee", ("Bean Stop", "Morning Cup"), 18, 60, 180),
    ("Cafe", "Lunch", ("Noon Table",), 14, 150, 450),
    ("Fun", "Cinema", ("Star Screen",), 3, 180, 500),
    ("Fun", "Games", ("Pixel Store",), 3, 100, 800),
    ("Clothes", "", ("Plain Threads",), 4, 300, 2500),
    ("Gifts", "", ("Ribbon Shop",), 2, 200, 1500),
)
# paid once a month: (category, subcategory, shop, price in UAH)
_RENT = ("Home", "Rent", "Flat Rent", 18000)
_UTILITIES = ("Home", "Utilities", "City Utilities", 2400)
_GYM = ("Health", "Gym", "Iron Room Gym", 900)
_SALARY = ("Income", "Salary", "Acme Studio salary", 160000)
_FREELANCE = ("Income", "Freelance", "Freelance payment", 800)
_UNMATCHED = ("Kiosk 14", "Unknown terminal", "Pop-up stall", "Card payment 7731", "Street vendor")
_COLOURS = {
    "Food": "#4caf50", "Home": "#3f7fd9", "Transport": "#f2a93b", "Health": "#e5565b", "Cafe": "#9b6b4a",
    "Fun": "#8e5bd0", "Clothes": "#d957a3", "Gifts": "#2fb3a8", "Income": "#6b8f23",
}
_MONTHS = 8
_MONTHS_AHEAD = 3
_ROWS_IN_MONTH = 300


def _first_days(today: date) -> list[date]:
    """The first day of the current month and of the months before it, oldest first."""
    months = [today.replace(day=1)]
    while len(months) < _MONTHS:
        months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    return months


def _next_months(today: date) -> list[date]:
    """The first day of each month planned ahead."""
    months = [today.replace(day=1)]
    while len(months) <= _MONTHS_AHEAD:
        months.append((months[-1] + timedelta(days=32)).replace(day=1))
    return months[1:]


def _account(account_id: str, name: str, owner: str, kind: str = "bank", currency: str = "UAH",
             role: str = "spending", cash_from: date | None = None, cash_opening: Decimal | None = None,
             opening_balance: Decimal | None = None) -> Account:
    return Account(id=account_id, name=name, currency=currency, owner=owner, role=role, include=True,
                   cash_from=cash_from, fx_income_floor_step=Decimal(5), cash_opening=cash_opening, kind=kind,
                   opening_balance=opening_balance)


def _rows(rng: random.Random, today: date) -> tuple[list[Transaction], list[Ruling]]:
    """Every transaction, and the month each salary belongs to: a salary is what starts a budget cycle."""
    rows: list[Transaction] = []
    rulings: list[Ruling] = []

    def add(day: date, account: str, shop: str, amount: Decimal | int, direction: str = "expense",
            currency: str = "UAH") -> str:
        row_id = f"demo-{len(rows):05d}"
        rows.append(Transaction(
            id=row_id, account_id=account, date=day, time=datetime.combine(day, time(rng.randint(8, 21), rng.randrange(60))),
            amount=Decimal(amount), currency=currency, direction=direction, mcc=None, description=shop, comment="",
            source="manual" if account == "cash" else "bank"))
        return row_id

    weights = [line[3] for line in _SPENDING]
    for first in _first_days(today):
        current = first == today.replace(day=1)
        days = today.day if current else monthrange(first.year, first.month)[1]
        salary = add(first, "main", _SALARY[2], _SALARY[3], "income")
        rulings.append(Ruling(id=f"{salary}-month", transaction_id=salary, kind="attribute",
                              payload={"budget_month": f"{first:%Y-%m}"}, created_by="import"))
        add(first if current else first.replace(day=15), "savings", _FREELANCE[2], _FREELANCE[3], "income", "USD")
        add(first, "main", _RENT[2], _RENT[3])
        if current:
            # two sure cafe rows, so that the category has spending even on the first day
            add(first, "main", "Bean Stop", 140)
            add(first, "main", "Noon Table", 320)
        else:  # utilities are still to pay this month, and the gym is closed by hand
            add(first.replace(day=20), "main", _UTILITIES[2], _UTILITIES[3])
            add(first.replace(day=5), "main", _GYM[2], _GYM[3])
        count = _ROWS_IN_MONTH * days // monthrange(first.year, first.month)[1] + rng.randint(-10, 10)
        for _ in range(max(count, 0)):
            _, _, shops, _, low, high = rng.choices(_SPENDING, weights)[0]
            account = rng.choices(("main", "second", "credit", "cash"), (60, 20, 15, 5))[0]
            add(first.replace(day=rng.randint(1, days)), account, rng.choice(shops), rng.randint(low, high))
    for shop in _UNMATCHED:
        add(today.replace(day=rng.randint(1, today.day)), "main", shop, rng.randint(50, 500))
    return rows, rulings


def _rules() -> list[Rule]:
    shops = [(shop, category, sub) for category, sub, names, *_ in _SPENDING for shop in names]
    shops += [(shop, category, sub) for category, sub, shop, _ in (_RENT, _UTILITIES, _GYM, _SALARY, _FREELANCE)]
    return [Rule(id=f"demo-rule-{i}", kind="categorize", priority=1, ordinal=i, match={"description_equals": shop},
                 result={"category": category, "subcategory": sub or None}, active=True, created_by="import")
            for i, (shop, category, sub) in enumerate(shops)]


def _plan(today: date, rows: list[Transaction]) -> list[PlanLine]:
    """A line for every subcategory in every month and in the next ones; the current month's cafe lines are set under what was spent."""
    share = sum(line[3] for line in _SPENDING)
    usual = {  # a tenth above what a full month brings on average, to the next 100
        (category, sub): (_ROWS_IN_MONTH * weight * (low + high) * 11 // (share * 20) // 100 + 1) * 100
        for category, sub, _, weight, low, high in _SPENDING
    }
    spent: dict[str, Decimal] = defaultdict(Decimal)
    for row in rows:
        if row.date >= today.replace(day=1):
            spent[row.description] += row.amount
    cafe = {("Cafe", sub): sum(spent[s] for s in names) * 4 // 5
            for category, sub, names, *_ in _SPENDING if category == "Cafe"}

    lines = []
    for first in _first_days(today) + _next_months(today):
        month, current = f"{first:%Y-%m}", first == today.replace(day=1)
        due = min(today.day + 3, monthrange(first.year, first.month)[1])

        def line(category: str, sub: str, amount: Decimal | int, due_day: int | None = None,
                 currency: str = "UAH", closed: bool = False) -> None:
            lines.append(PlanLine(
                id=f"demo-plan-{month}-{category}-{sub}", budget_month=month, category=category, subcategory=sub,
                currency=currency, amount=Decimal(amount), source=None, handed_over=False, due_day=due_day,
                closed=closed))

        for key, amount in (usual | cafe if current else usual).items():
            line(*key, amount)
        line(*_RENT[:2], _RENT[3], due_day=1)
        line(*_UTILITIES[:2], _UTILITIES[3] + 100, due_day=due)
        line(*_GYM[:2], _GYM[3], due_day=due, closed=current)
        line(*_SALARY[:2], _SALARY[3], due_day=1)
        line(*_FREELANCE[:2], _FREELANCE[3], due_day=15, currency="USD")
    return lines


def demo_inputs(today: date) -> Demo:
    rng = random.Random(49)
    rows, rulings = _rows(rng, today)
    start = _first_days(today)[0]
    rates = [
        FxRate(id=f"demo-fx-{day}", date=day, rate=Decimal(rng.randint(4100, 4200)) / 100, kind="official",
               method="demo")
        for day in (start + timedelta(days=n) for n in range((today - start).days + 1))
    ]
    moves = tuple(
        DemoTransfer(_first_days(today)[month].replace(day=10), source, target, Decimal(amount), note)
        for month, source, target, amount, note in (
            (-4, "cash", "debt", 2000, "lent"), (-3, "cash", "debt", 500, None), (-2, "debt", "cash", 1000, "paid back"),
        )
    )
    # enough at the start that the cash never goes below zero
    opening = sum((r.amount for r in rows if r.account_id == "cash"), Decimal(5000))
    accounts = [
        _account("main", "Main card", "alex", role="income"),
        _account("second", "Second card", "sam"),
        _account("savings", "Savings", "alex", currency="USD"),
        _account("cash", "Cash", "alex", "cash", cash_from=start, cash_opening=opening),
        _account("credit", "Credit card", "alex"),
        _account("debt", "Loan to a friend", "alex", "debt", opening_balance=Decimal(0)),
        _account("investment", "Index fund", "alex", "investment", opening_balance=Decimal(50000)),
    ]
    read_at = datetime.combine(today, time(9), UTC)
    balances = tuple(
        BankBalance(account_id, Decimal(amount), currency, read_at, limit)
        for account_id, amount, currency, limit in (
            ("main", "42150.40", "UAH", None), ("second", "8300.00", "UAH", None), ("savings", "6400.00", "USD", None),
            ("credit", "21500.00", "UAH", Decimal(30000)),
        )
    )
    imported = {
        "owners": [Owner(id="alex", display="Alex", counterparty_strings=(), budget=True),
                   Owner(id="sam", display="Sam", counterparty_strings=(), budget=False)],
        "accounts": accounts,
        "transactions": rows,
        "rules": _rules(),
        "rulings": rulings,
        "categories": list(_COLOURS),
        "category_colours": dict(_COLOURS),
        "fx_rates": rates,
        "plan_lines": _plan(today, rows),
    }
    return Demo(imported, balances, (BalanceRate("USD", rates[-1].rate, today),), moves)


def load_demo(conn: store.Connection, today: date) -> bool:
    """Write the made-up data into an empty store, or finish a load that stopped; False and no write when the store
    has other data. The balances are written last: made-up rows with no balance mean the load stopped."""
    found = store.counts(conn)
    if found["owners"] or found["accounts"] or found["transactions"]:
        rows = () if found["balances"] else store.load_inputs(conn, today=today).transactions
        if not rows:
            return False
        today = max(row.date for row in rows)  # the made-up data has a row on the day it was made for
        if {row.id for row in rows} != {row.id for row in demo_inputs(today).imported["transactions"]}:
            return False
    demo = demo_inputs(today)
    store.replace_imported(conn, **demo.imported)
    # a debt transfer is booked to this category; it is the app's own, not one the made rows use
    if "Debts" not in store.load_category_names(conn):
        store.add_category(conn, "Debts")
    store.set_category_colour(conn, "Debts", "#8a8f98")
    for move in demo.transfers[found["transfers"]:]:
        transfers.record(
            conn, date=move.date, from_account=move.from_account, to_account=move.to_account, amount=move.amount,
            note=move.note, today=today, now=datetime.combine(today, time(12)))
    rebuild(conn, today=today)
    store.save_balances(conn, demo.balances, demo.balance_rates)
    return True
