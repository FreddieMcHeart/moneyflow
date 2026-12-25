"""The small readers a page is made from: each one returns only what it was asked for. Mock data only."""

import os
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest
from pymongo import MongoClient, monitoring
from pymongo.uri_parser import parse_uri

from moneyflow.core.cycles import Cycle
from moneyflow.core.model import BuildRefused, FxRate, LedgerEntry, PlanLine
from moneyflow.core.reports import MonthSummary
from moneyflow.core.screens import StoredRow
from moneyflow.core.totals import TotalCell, month_totals
from moneyflow.storage import mongo, store
from tests.conftest import is_firestore
from tests.core._builders import account, owner, ruling, tx
from tests.seed_ledger import seed_ledger

_OLD = "the stored results are from an older version, run: python -m moneyflow rebuild"


def _e(
    tid: str, month: str | None, category: str | None, amount: str, *, part: int = 0, subcategory: str | None = None,
    currency: str = "UAH", status: str = "kept", direction: str = "expense", uah: str | None = None, day: int = 5,
) -> LedgerEntry:
    in_uah = D(uah) if uah else D(amount) if currency == "UAH" else None
    return LedgerEntry(
        tid, part, date(2031, 3, day), "acc1", category, subcategory, D(amount), currency, status, None, "rule:r",
        direction, None, month, in_uah, None, None,  # type: ignore[arg-type]
    )


_LEDGER = (
    _e("pay", "2031-03", "Income", "7001.00", direction="income", day=1),
    _e("food", "2031-03", "Food", "-41.17", subcategory="Cafe", day=9),
    _e("split", "2031-03", "Food", "-13.00", day=7),
    _e("split", "2031-03", "Rent", "-29.00", part=1, day=7),
    _e("usd", "2031-03", "Food", "-3.30", currency="USD", uah="-137.00", day=8),
    _e("lost", "2031-03", None, "-19.19", status="unresolved", day=12),
    _e("gone", "2031-03", None, "-88.00", status="excluded", day=13),
    _e("other", "2031-04", "Rent", "-501.00", day=15),
    _e("lost-april", "2031-04", None, "-23.00", status="unresolved", day=16),
    _e("lost-outside", None, None, "-31.00", status="unresolved", day=2),
    _e("kept-outside", None, "Rent", "-61.00", day=3),
)


def _inputs(store_conn, *, transactions=(), rulings=(), plan_lines=(), fx_rates=(), accounts=()):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=accounts or (account(),), transactions=transactions, rules=(),
        rulings=rulings, categories=("Food", "Income", "Rent"), fx_rates=fx_rates, plan_lines=plan_lines,
        category_colours={},
    )


def _seed_rows(store_conn):
    """_LEDGER stored with a transaction behind every entry: text, a card code and two category rulings."""
    ids = dict.fromkeys(e.transaction_id for e in _LEDGER)
    transactions = tuple(
        replace(tx(i, description=f"shop {i}", comment=f"note {i}" if i == "food" else ""), mcc=5812 if i == "food" else None)
        for i in ids
    )
    rulings = tuple(ruling(f"category:{i}", i, "Food") for i in ("food", "usd"))
    _inputs(store_conn, transactions=transactions, rulings=rulings)
    # an import stores every ruling as its own, so the second owner is set afterwards
    store_conn.db.rulings.update_one({"_id": "category:food"}, {"$set": {"created_by": "operator"}})
    seed_ledger(store_conn, _LEDGER, summaries=())


def _summary(month: str, start: date, end: date | None) -> MonthSummary:
    return MonthSummary(month, start, end, False, None, None, {"UAH": D("5.00")}, {"USD": D("-2.00")}, None)


_SUMMARIES = (  # newest first, so the stored order is not the order by start
    _summary("2031-05", date(2031, 5, 3), None),
    _summary("2031-04", date(2031, 4, 4), date(2031, 5, 2)),
    _summary("2031-03", date(2031, 3, 6), date(2031, 4, 3)),
)
_CYCLES = (
    Cycle("2031-03", date(2031, 3, 6), date(2031, 4, 3)),
    Cycle("2031-04", date(2031, 4, 4), date(2031, 5, 2)),
    Cycle("2031-05", date(2031, 5, 3), None),
)


def test_a_cycle_is_one_per_month_in_start_order_and_the_last_has_no_end(store_conn):
    _inputs(store_conn)
    seed_ledger(store_conn, (), summaries=_SUMMARIES)
    assert store_conn.db.month_summaries.count_documents({}) == 6  # two currencies each
    assert store.load_cycles(store_conn) == _CYCLES


def _plant_entry(store_conn):
    store_conn.db.ledger_entries.insert_one({"_id": "planted|0"})


@pytest.mark.parametrize("state", [None, {"_id": "ledger", "version": 4}, {"_id": "ledger", "version": 4, "shape": 1}],
                         ids=["no build state", "no shape", "shape 1"])
def test_results_of_an_older_shape_are_refused_with_the_command_to_run(store_conn, state):
    if state:
        store_conn.db.build_state.insert_one(state)
    _plant_entry(store_conn)
    with pytest.raises(BuildRefused) as refused:
        store.load_cycles(store_conn)
    assert str(refused.value) == str(BuildRefused(_OLD, None))


def test_an_empty_database_opens_until_it_holds_an_entry_of_no_shape(store_conn):
    assert store.load_cycles(store_conn) == ()
    store_conn.db.build_state.insert_one({"_id": "ledger", "version": 2, "shape": 1})
    assert store.load_cycles(store_conn) == ()
    _plant_entry(store_conn)
    with pytest.raises(BuildRefused):
        store.load_cycles(store_conn)


def test_results_of_shape_2_open(store_conn):
    _inputs(store_conn, transactions=(tx("food"),))
    seed_ledger(store_conn, (_e("food", "2031-03", "Food", "-41.17"),), summaries=_SUMMARIES)
    assert store_conn.db.build_state.find_one({"_id": "ledger"})["shape"] == 2
    assert store.load_cycles(store_conn) == _CYCLES


_MONEY = ("spent", "spent_uah", "income", "income_uah")


def _as_text(cells):
    """Equal decimals may differ in exponent; the text does not."""
    return [tuple(str(getattr(c, f)) for f in _MONEY) for c in cells]


def _march_cells():
    zero = D("0.00")

    def spent(category, subcategory, currency, own, uah, count, day):
        return TotalCell(category, subcategory, currency, D(own), D(uah), count, zero, zero, 0, date(2031, 3, day))

    return (
        TotalCell(None, None, "UAH", zero, zero, 0, zero, zero, 0, None),
        spent("Food", None, "UAH", "-13.00", "-13.00", 1, 7),
        spent("Food", None, "USD", "-3.30", "-137.00", 1, 8),
        spent("Food", "Cafe", "UAH", "-41.17", "-41.17", 1, 9),
        TotalCell("Income", None, "UAH", zero, zero, 0, D("7001.00"), D("7001.00"), 1, date(2031, 3, 1)),
        spent("Rent", None, "UAH", "-29.00", "-29.00", 1, 7),
    )


def test_month_cells_are_the_totals_of_that_month_with_no_name_as_none_and_the_cents_kept(store_conn):
    _seed_rows(store_conn)
    cells = store.load_month_cells(store_conn, "2031-03")
    assert cells == _march_cells() == month_totals(_LEDGER)["2031-03"]
    assert _as_text(cells) == _as_text(_march_cells())
    assert store.load_month_cells(store_conn, "2031-07") == ()


def test_all_cells_are_every_month_with_the_rows_of_no_month_under_none(store_conn):
    _seed_rows(store_conn)
    months = store.load_all_cells(store_conn)
    assert months == month_totals(_LEDGER)
    assert set(months) == {"2031-03", "2031-04", None}
    assert _as_text(months["2031-03"]) == _as_text(_march_cells())


def test_income_in_dollars_keeps_its_own_amount_apart_from_the_hryvnia_one(store_conn):
    _inputs(store_conn, transactions=(tx("pay-usd"),))
    seed_ledger(store_conn, (_e("pay-usd", "2031-03", "Income", "90.00", currency="USD", uah="3735.00", direction="income"),), summaries=())
    (cell,) = store.load_month_cells(store_conn, "2031-03")
    assert (cell.income, cell.income_uah, cell.income_count) == (D("90.00"), D("3735.00"), 1)


def _stored(tid, part=0, *, comment="", mcc=None, whole_row=True, ruling_owner=None) -> StoredRow:
    entry = next(e for e in _LEDGER if (e.transaction_id, e.part) == (tid, part))
    return StoredRow(entry, f"shop {tid}", comment, mcc, whole_row, ruling_owner)


def _by_key(rows):
    return sorted(rows, key=lambda r: (r.entry.transaction_id, r.entry.part))


def _march_rows():
    return [
        _stored("food", comment="note food", mcc=5812, ruling_owner="operator"),
        _stored("lost"),
        _stored("pay"),
        _stored("split", whole_row=False),
        _stored("split", 1, whole_row=False),
        _stored("usd", ruling_owner="import"),
    ]


def test_rows_are_the_month_and_statuses_asked_for_with_their_copies(store_conn):
    _seed_rows(store_conn)
    assert _by_key(store.load_rows(store_conn, "2031-03", ("kept", "unresolved"))) == _march_rows()
    assert _by_key(store.load_rows(store_conn, "2031-03", ("unresolved",))) == [_stored("lost")]


class _Replies(monitoring.CommandListener):
    """Every document the server sent back for a read of ledger_entries."""

    def __init__(self):
        self.documents: list[dict] = []

    def started(self, event):
        pass

    def failed(self, event):
        pass

    def succeeded(self, event):
        cursor = event.reply.get("cursor", {})
        if cursor.get("ns", "").endswith(".ledger_entries"):
            self.documents += cursor.get("firstBatch", cursor.get("nextBatch", []))


def test_rows_need_no_time_and_do_not_read_it(store_conn, store_url):
    _seed_rows(store_conn)
    replies = _Replies()
    with MongoClient(store_url, tz_aware=False, event_listeners=[replies]) as client:
        watched = mongo.MongoStore(client, client[parse_uri(store_url)["database"]])
        assert len(store.load_rows(watched, "2031-03", ("kept", "unresolved"))) == 6
    assert len(replies.documents) == 6
    assert [d for d in replies.documents if "time" in d] == []
    store_conn.db.ledger_entries.update_many({}, {"$unset": {"time": ""}})
    assert _by_key(store.load_rows(store_conn, "2031-03", ("kept", "unresolved"))) == _march_rows()


def test_the_unresolved_count_takes_every_month_and_the_rows_outside_every_cycle(store_conn):
    _seed_rows(store_conn)
    assert store.count_unresolved(store_conn) == 3


def _line(month: str) -> PlanLine:
    return PlanLine(f"{month}|Food||UAH", month, "Food", "", "UAH", D("77.00"), None, False)


@pytest.mark.parametrize(
    ("limits", "months"),
    [
        ({"first": "2031-03", "last": "2031-05"}, ("03", "04", "05")),
        ({"first": "2031-05"}, ("05", "06")),
        ({"last": "2031-03"}, ("02", "03")),
        ({"first": "2031-04", "last": "2031-04"}, ("04",)),
    ],
    ids=["both", "first only", "last only", "one month"],
)
def test_plan_lines_take_the_months_from_first_to_last_both_included(store_conn, limits, months):
    every = tuple(_line(f"2031-0{n}") for n in range(2, 7))
    _inputs(store_conn, plan_lines=every)
    assert store.load_plan_lines(store_conn) == every
    assert store.load_plan_lines(store_conn, **limits) == tuple(_line(f"2031-{m}") for m in months)


def test_official_rates_are_the_official_ones_only_in_id_order(store_conn):
    def rate(rate_id, day, value, kind):
        return FxRate(rate_id, date(2031, 3, day), D(value), kind, "test")

    late = rate("b-rate", 2, "41.2500", "official")
    early = rate("a-rate", 9, "41.7777", "official")
    others = tuple(rate(f"c-{kind}", 5, "99.0000", kind) for kind in ("sell", "effective", "midpoint"))
    _inputs(store_conn, fx_rates=(late, *others, early))
    assert store.load_official_rates(store_conn) == (early, late)


def test_account_names_are_by_account_id(store_conn):
    _inputs(store_conn, accounts=(replace(account("acc1"), name="Black card"), replace(account("acc2"), name="Jar")))
    assert store.load_account_names(store_conn) == {"acc1": "Black card", "acc2": "Jar"}


def test_the_latest_bank_day_skips_a_later_manual_row(store_conn):
    _inputs(store_conn, transactions=(
        tx("b1", day=4, month=3), tx("b2", day=11, month=3), tx("m1", day=27, month=3, source="manual"),
    ))
    assert store.latest_bank_day(store_conn) == date(2026, 3, 11)


def test_there_is_no_latest_bank_day_until_there_is_a_bank_row(store_conn):
    manual = tx("m1", day=27, month=3, source="manual")
    _inputs(store_conn, transactions=(manual,))
    assert store.latest_bank_day(store_conn) is None
    _inputs(store_conn, transactions=(manual, tx("b1", day=4, month=3)))
    assert store.latest_bank_day(store_conn) == date(2026, 3, 4)


def _examined(conn, read) -> tuple[object, int]:
    """(what the read returned, the documents the server looked at for it), from the profiler of the _test database.

    Firestore has no profiler: the count is None there, and only the returned value is checked.
    """
    if is_firestore(os.environ["MONEYFLOW_TEST_MONGO_URL"]):
        return read(conn), None
    conn.db.command("profile", 2)
    try:
        result = read(conn)
    finally:
        conn.db.command("profile", 0)
    seen = sum(op.get("docsExamined", 0) for op in conn.db.system.profile.find({"op": "query"}))
    conn.db.system.profile.drop()
    return result, seen


def test_the_latest_bank_day_examines_one_transaction_past_newer_manual_rows(store_conn):
    manual = tuple(tx(f"m{n}", day=1 + n % 20, month=4, source="manual") for n in range(50))
    _inputs(store_conn, transactions=(tx("b1", day=4, month=3), *manual))
    day, examined = _examined(store_conn, store.latest_bank_day)
    assert day == date(2026, 3, 4)
    assert examined in (1, None)


def test_the_official_rates_examine_only_the_rates_returned(store_conn):
    kinds = ("official", "sell", "effective", "midpoint")
    rates = tuple(FxRate(f"{kind}-{n}", date(2031, 3, n), D("41.0000"), kind, "test") for kind in kinds for n in (1, 2))
    _inputs(store_conn, fx_rates=rates)
    returned, examined = _examined(store_conn, store.load_official_rates)
    assert len(returned) == 2
    assert examined in (2, None)
