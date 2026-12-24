"""Made-up data (MF-49/T4, spec section 4): the lists and numbers here are the plan's."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.model import Account, Owner, Transaction
from moneyflow.services import screens
from moneyflow.services import transfers as transfers_service
from moneyflow.services.check import check
from moneyflow.services.demo import demo_inputs, load_demo
from moneyflow.storage import mongo, store

# day 1, day 15 and the last day of a month, then the end of February and the start of a year
DAYS = (date(2026, 10, 1), date(2026, 10, 15), date(2026, 10, 31), date(2026, 2, 28), date(2026, 1, 1))
IDS = [d.isoformat() for d in DAYS]
SUBCATEGORIES = {
    "Food": {"Groceries", "Delivery"}, "Home": {"Rent", "Utilities"}, "Transport": {"Fuel", "Taxi"},
    "Health": {"Pharmacy", "Gym"}, "Cafe": {"Coffee", "Lunch"}, "Fun": {"Cinema", "Games"},
    "Clothes": set(), "Gifts": set(), "Income": {"Salary", "Freelance"},
}


def _made(today):
    demo = demo_inputs(today)
    assert demo.imported, "demo_inputs made nothing"
    return demo


def _months_back(today, count):
    """"YYYY-MM" of the month of `today` and of the `count - 1` before it."""
    first = today.year * 12 + today.month - 1
    return {f"{n // 12}-{n % 12 + 1:02d}" for n in range(first - count + 1, first + 1)}


# ---------------------------------------------------------------- the data itself


@pytest.mark.parametrize("today", DAYS, ids=IDS)
def test_the_same_day_gives_the_same_data(today):
    assert _made(today) == demo_inputs(today)


def test_another_day_in_another_month_gives_other_data():
    assert _made(date(2026, 10, 15)) != demo_inputs(date(2026, 11, 20))


def test_the_people_are_alex_who_owns_the_budget_and_sam():
    owners = _made(DAYS[1]).imported["owners"]
    assert sorted((o.display, o.budget) for o in owners) == [("Alex", True), ("Sam", False)]


def test_the_accounts():
    demo = _made(DAYS[1])
    accounts = demo.imported["accounts"]
    assert Counter(a.kind for a in accounts) == {"bank": 4, "cash": 1, "debt": 1, "investment": 1}
    assert Counter(a.currency for a in accounts if a.kind == "bank") == {"UAH": 3, "USD": 1}
    assert [a.currency for a in accounts if a.kind == "cash"] == ["UAH"]
    limited = {b.account_id for b in demo.balances if b.credit_limit}
    assert [(a.kind, a.currency) for a in accounts if a.id in limited] == [("bank", "UAH")]


def test_the_categories_and_their_subcategories():
    imported = _made(DAYS[1]).imported
    assert set(imported["categories"]) == set(SUBCATEGORIES)
    assert set(imported["category_colours"]) == set(SUBCATEGORIES)
    ruled = {(r.result["category"], r.result.get("subcategory")) for r in imported["rules"] if r.kind == "categorize"}
    assert {(c, s) for c, subs in SUBCATEGORIES.items() for s in subs} <= ruled


@pytest.mark.parametrize("today", DAYS, ids=IDS)
def test_eight_months_of_about_300_transactions_and_none_after_today(today):
    transactions = _made(today).imported["transactions"]
    assert transactions
    assert max(t.date for t in transactions) <= today
    by_month = Counter(f"{t.date:%Y-%m}" for t in transactions)
    assert set(by_month) == _months_back(today, 8)
    full = {m: n for m, n in by_month.items() if m != f"{today:%Y-%m}"}
    assert len(full) == 7
    assert all(270 <= n <= 330 for n in full.values()), full


@pytest.mark.parametrize("today", DAYS, ids=IDS)
def test_there_is_a_usd_rate_for_every_day_used(today):
    imported = _made(today).imported
    rated = {r.date for r in imported["fx_rates"] if r.kind == "official"}
    assert not {t.date for t in imported["transactions"]} - rated
    assert "USD" in {r.currency for r in demo_inputs(today).balance_rates}


@pytest.mark.parametrize("today", DAYS, ids=IDS)
def test_the_plan_goes_3_months_ahead_with_real_due_days(today):
    lines = _made(today).imported["plan_lines"]
    n = today.year * 12 + today.month - 1
    ahead = {f"{m // 12}-{m % 12 + 1:02d}" for m in range(n + 1, n + 4)}
    assert {line.budget_month for line in lines} == _months_back(today, 8) | ahead
    for line in lines:
        if line.due_day is not None:
            date.fromisoformat(f"{line.budget_month}-{line.due_day:02d}")  # raises when the month has no such day


# ---------------------------------------------------------------- a loaded store


@dataclass
class Loaded:
    """What was read from one loaded store, so that each day is loaded once and later wipes don't matter."""

    today: date
    first: bool
    seen: dict

    def __getitem__(self, name):
        assert self.first is True, "load_demo did not load an empty store"
        return self.seen[name]


def _wipe(conn):
    for name in mongo.COLLECTIONS:
        conn.db[name].delete_many({})


def _read(conn, today):
    seen = {f"cycle_{view}": screens.cycle(conn, today=today, month=None, view=view) for view in ("ALL", "UAH", "USD")}
    seen["meta"] = screens.meta(conn, today=today)
    seen["months"] = screens.months(conn, today=today, view="ALL")
    seen["transactions"] = screens.transactions(conn, today=today, month=None, view="ALL", category=None, text=None)
    seen["plan"] = screens.plan(conn, today=today, view="ALL")
    seen["categories"] = screens.categories(conn, today=today)
    seen["accounts"] = transfers_service.accounts(conn, today=today)
    seen["ledger"] = store.load_ledger(conn)
    seen["transfers"] = store.load_transfers(conn)
    seen["differences"] = check(conn, today=today)
    return seen


@pytest.fixture(scope="module", params=DAYS, ids=IDS)
def loaded(request, mongo_db_url):
    today = request.param
    with mongo.connect(mongo_db_url) as conn:
        _wipe(conn)
        first = load_demo(conn, today)
        seen = {}
        if first:
            seen = _read(conn, today)
            before = store.counts(conn)
            seen["second"] = load_demo(conn, today)
            seen["counts"] = (before, store.counts(conn))
        yield Loaded(today, first, seen)
        _wipe(conn)


def _sub(cycle, category, subcategory):
    found = [s for c in cycle.categories if c.category == category for s in c.subcategories
             if s.subcategory == subcategory]
    assert len(found) == 1, f"no line {category} / {subcategory} in this cycle"
    return found[0]


def _coming(cycle):
    return {(i.category, i.subcategory): i.days for i in cycle.coming_up}


def test_cafe_is_over_its_plan(loaded):
    cafe = [c for c in loaded["cycle_ALL"].categories if c.category == "Cafe"]
    assert [(c.plan > 0, c.state) for c in cafe] == [(True, "over")]


def test_rent_is_paid(loaded):
    rent = _sub(loaded["cycle_ALL"], "Home", "Rent")
    assert rent.plan > 0 and rent.spent > 0
    assert rent.plan - rent.spent < 2  # the app's own "paid"
    assert ("Home", "Rent") not in _coming(loaded["cycle_ALL"])


def test_utilities_is_due_in_the_next_7_days(loaded):
    coming = _coming(loaded["cycle_ALL"])
    assert ("Home", "Utilities") in coming
    assert 0 <= coming["Home", "Utilities"] <= 7


def test_gym_is_closed_by_hand(loaded):
    assert _sub(loaded["cycle_ALL"], "Health", "Gym").closed is True
    assert ("Health", "Gym") not in _coming(loaded["cycle_ALL"])


def test_exactly_5_rows_wait_for_review(loaded):
    assert len(loaded["cycle_ALL"].to_review) == 5
    assert len(loaded["transactions"].to_review) == 5
    assert loaded["meta"].to_review_count == 5


@pytest.mark.parametrize("view", ["UAH", "USD"])
def test_the_current_month_has_income_in(loaded, view):
    stats = loaded[f"cycle_{view}"].stats
    assert stats.income_count >= 1 and stats.income > 0


def test_the_months_page_has_8_months_and_the_newest_is_open(loaded):
    overview = loaded["months"].overview
    assert len(overview) == 8
    assert [r.open for r in overview] == [True] + [False] * 7
    assert overview[0].month == loaded["cycle_ALL"].headline.month


def test_the_other_pages_have_something_on_them(loaded):
    assert loaded["transactions"].groups
    plan = loaded["plan"]
    assert plan.open_month == loaded["cycle_ALL"].headline.month
    assert {"Cafe", "Home", "Health"} <= {c.category for c in plan.categories}
    shown = {c.category: set(c.subcategories) for c in loaded["categories"].categories}
    assert set(shown) >= set(SUBCATEGORIES)
    assert all(subs <= shown[c] for c, subs in SUBCATEGORIES.items()), shown


def test_every_account_has_a_balance(loaded):
    rows = loaded["accounts"]["accounts"]
    assert len(rows) == 7
    assert [r["name"] for r in rows if r["balance"] is None] == []


def test_the_transfers_are_added(loaded):
    stored = loaded["transfers"]
    made = demo_inputs(loaded.today).transfers
    assert made
    assert Counter((t.date, t.from_account, t.to_account, t.amount) for t in stored) == Counter(
        (t.date, t.from_account, t.to_account, t.amount) for t in made)


def test_the_ledger_totals_are_the_sums_of_the_rows_made(loaded):
    ledger = loaded["ledger"]
    made = {t.id: t for t in _made(loaded.today).imported["transactions"]}
    expected, found = defaultdict(Decimal), defaultdict(Decimal)
    for t in made.values():
        expected[f"{t.date:%Y-%m}", t.currency] += t.amount if t.direction == "income" else -t.amount
    # transfers add rows of their own; only the rows of the made transactions are summed
    own = [e for e in ledger if e.transaction_id in made]
    assert {e.transaction_id for e in own} == set(made)
    for e in own:
        found[f"{e.date:%Y-%m}", e.currency] += e.amount
    assert dict(found) == dict(expected)


def test_rows_get_their_category_from_rules(loaded):
    ledger = loaded["ledger"]
    imported = _made(loaded.today).imported
    assert [r.id for r in imported["rulings"] if r.kind == "category"] == []
    ids = {t.id for t in imported["transactions"]}
    decided = [e.decided_by or "" for e in ledger if e.transaction_id in ids and e.category is not None]
    assert decided
    assert [d for d in decided if not d.startswith("rule:")] == []


def test_a_second_load_changes_nothing(loaded):
    assert loaded["second"] is False
    before, after = loaded["counts"]
    assert before == after


def test_the_stored_results_match_the_data(loaded):
    differences = loaded["differences"]
    assert differences
    assert {n: d for n, d in differences.items() if d.missing or d.extra or d.changed} == {}


def test_a_category_debts_made_before_the_load_is_kept(store_conn):
    store.add_category(store_conn, "Debts")
    assert load_demo(store_conn, DAYS[1]) is True
    assert len(store.load_transfers(store_conn)) == len(demo_inputs(DAYS[1]).transfers)


# ---------------------------------------------------------------- a store with data stays as it is


@pytest.mark.parametrize("kept", ["owners", "accounts", "transactions"])
def test_a_store_with_data_is_left_alone(store_conn, kept):
    owner = Owner(id="o1", display="Kim", counterparty_strings=(), budget=True)
    account = Account(id="a1", name="Card", currency="UAH", owner="o1", role="spending", include=True,
                      cash_from=None, fx_income_floor_step=Decimal(5), cash_opening=None, kind="bank")
    row = Transaction(id="t1", account_id="a1", date=DAYS[1], time=datetime(2026, 10, 15, 12),
                      amount=Decimal("1.00"), currency="UAH", direction="expense", mcc=None,
                      description="Shop", comment="", source="bank")
    store.replace_imported(store_conn, owners=[owner], accounts=[account], transactions=[row], rules=[],
                           rulings=[], categories=[], fx_rates=[], category_colours={})
    # the store refuses an account with no owner, so the others are taken out afterwards
    for name in {"owners", "accounts", "transactions"} - {kept}:
        store_conn.db[name].delete_many({})
    before = store.counts(store_conn)
    assert before[kept] == 1
    assert load_demo(store_conn, DAYS[1]) is False
    assert store.counts(store_conn) == before
