"""Entries of the kind manual, and the NBU rate one in USD needs.

Synthetic data only. Salaries pay1 and pay2 on the account inc start the cycles 2026-01 and 2026-02. The UAH account
acc1 has the row e1, put into food by a category ruling; acc2 and the USD account usd are empty, off is not included,
alice is a debt account. The store has no rate. No test opens a connection: the fetch is a fake, urllib is blocked.
"""

import dataclasses
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.adapters import rates
from moneyflow.core.model import BuildRefused, FxRate
from moneyflow.services import category_edit, entries
from moneyflow.services.change import change, preview
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import account, attribute_ruling, debt_account, owner, ruling, tx
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build, dump
from tests.services.test_entries import ledger_effect
from tests.settings_helpers import CALENDAR_MESSAGE, by_calendar, in_currency, put_settings
from tests.store_rows import insert_row
import re

COLLECTIONS = (*mongo.COLLECTIONS, "entry_changes")
OLD = datetime(2020, 1, 2, 3, 4, 5, 6000)
DAY = "2026-02-10"
RATE_ID = f"official-{DAY}"
REFUSALS = (entries.EntryRefused, rates.NoRate)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)


def accounts():
    return (
        account("acc1"), account("acc2"), account("usd", currency="USD", income_floor_step="1"),
        account("inc", role="income"), account("off", include=False), debt_account("alice", "alice", "500.00"),
    )


def seed(conn):
    salaries = tuple(
        tx(f"pay{month}", account_id="inc", amount="5000.00", direction="income", day=1, month=month)
        for month in (1, 2))
    rulings = (
        *(attribute_ruling(f"pay{month}", f"2026-{month:02}") for month in (1, 2)),
        ruling("override:e1", "e1", "food"),
    )
    store.replace_imported(
        conn, owners=(owner(),), accounts=accounts(), transactions=salaries + (tx("e1", day=5, month=2),), rules=(),
        rulings=tuple(dataclasses.replace(r, created_by="import") for r in rulings),
        categories=("Debts", "Income", "food", "misc"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)
    store.add_subcategory(conn, "food", "cafe")


@pytest.fixture
def conn(store_conn):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


# ---------------------------------------------------------------- the entries


def entry(**changes):
    return {
        "key": "m1", "date": DAY, "account": "acc1", "amount": "12.30", "direction": "expense", "category": "food",
        "subcategory": "cafe", "description": "paid cash", "note": "n1", **changes,
    }


def usd(**changes):
    return entry(account="usd", amount="12.34", **changes)


CASES = {
    "expense": entry(),
    "no-subcategory": entry(subcategory=None),
    "income": entry(direction="income", amount="50.00", category="Income", subcategory=None),
}
OTHER = entry(date="2026-02-11", account="acc2", amount="7.05", direction="income", category="misc",
              subcategory=None, description="other", note="n2")


class Fetch:
    """A fake fetch that answers with one rate for the asked day and counts its calls."""

    def __init__(self, rate="41.4567"):
        self.rate, self.asked = rate, []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        day = url.split("date=")[1][:8]
        return f'[{{"cc": "USD", "rate": {self.rate}, "exchangedate": "{day[6:]}.{day[4:6]}.{day[:4]}"}}]'.encode()


def to_set(conn, raw, fetch=None):
    fetch = fetch or Fetch()
    return entries.to_set(conn, "manual", raw, fetch=fetch)


def do_set(conn, raw, fetch=None):
    return change(conn, to_set(conn, raw, fetch), today=TODAY)


def set_(conn, raw, fetch=None):
    result = do_set(conn, raw, fetch)
    assert conn.db.transactions.find_one({"_id": raw["key"]}) is not None, "not stored"
    return result


def remove(conn, key="m1"):
    return change(conn, entries.to_remove(conn, "manual", key), today=TODAY)


def undo(conn, number):
    return change(conn, entries.to_undo(conn, number), today=TODAY)


def listed(conn, key="m1"):
    return [e for e in entries.listing(conn, "manual") if e["key"] == key]


def everything(conn):
    return dump(conn, *COLLECTIONS)


def documents(conn, key="m1"):
    """The transaction and every ruling on it."""
    return conn.db.transactions.find_one({"_id": key}), list(conn.db.rulings.find({"transaction_id": key}))


def age(conn, key="m1"):
    conn.db.rulings.update_many({"transaction_id": key}, {"$set": {"created_at": OLD}})
    return documents(conn, key)


def row(conn, key="m1"):
    found = list(conn.db.ledger_entries.find({"transaction_id": key}))
    return found[0] if len(found) == 1 else {}


def money(conn, key="m1"):
    found = row(conn, key)
    return tuple(None if found.get(f) is None else found[f].to_decimal() for f in ("amount", "amount_uah"))


def stored_rates(conn):
    return list(conn.db.fx_rates.find())


def plant_rate(conn, rate="40", kind="official", day=10):
    insert_row(conn, "fx_rates", {
        "id": f"{kind}-2026-02-{day:02}", "date": date(2026, 2, day), "rate": Decimal(rate), "kind": kind,
        "method": "nbu" if kind == "official" else "bank-currency",
    })


def assert_no_dangling_ruling(conn):
    known = {t["_id"] for t in conn.db.transactions.find()}
    assert {r["transaction_id"] for r in conn.db.rulings.find()} <= known


# ---------------------------------------------------------------- the stored documents


def a_transaction(account="acc1", amount="12.30", currency="UAH", direction="expense"):
    return {
        "_id": "m1", "id": "m1", "account_id": account, "date": datetime(2026, 2, 10),
        "time": datetime(2026, 2, 10, 12, 0), "amount": Decimal128(amount), "currency": currency,
        "direction": direction, "mcc": None, "description": "paid cash", "comment": "n1", "source": "manual",
    }


def a_category_ruling(category="food", subcategory="cafe"):
    return {
        "_id": "manual:m1", "id": "manual:m1", "transaction_id": "m1", "kind": "category",
        "payload": {"category": category, "subcategory": subcategory, "note": "n1"},
    }


# name -> the transaction and its ruling without who and when
DOCUMENTS = {
    "expense": (a_transaction(), a_category_ruling()),
    "no-subcategory": (a_transaction(), a_category_ruling(subcategory=None)),
    "income": (a_transaction(amount="50.00", direction="income"), a_category_ruling("Income", None)),
    "usd": (a_transaction(account="usd", amount="12.34", currency="USD"), a_category_ruling()),
}


@pytest.mark.parametrize(("name", "raw"), [*CASES.items(), ("usd", usd())], ids=[*CASES, "usd"])
def test_set_stores_the_document(conn, name, raw):
    expected, ruled = DOCUMENTS[name]

    set_(conn, raw)

    stored, rulings = documents(conn)
    assert stored == expected
    assert [{k: v for k, v in r.items() if k not in ("created_by", "created_at")} for r in rulings] == [ruled]
    assert rulings[0]["created_by"] == "operator" and isinstance(rulings[0]["created_at"], datetime)


# ---------------------------------------------------------------- list, replace, remove, undo


@pytest.mark.parametrize("raw", CASES.values(), ids=CASES)
def test_listing_gives_back_what_set_takes(conn, raw):
    set_(conn, raw)
    assert listed(conn) == [{**raw, "budget_month": None, "created_by": "operator"}]
    again = {k: v for k, v in listed(conn)[0].items() if k != "created_by"}
    set_(conn, again)
    assert listed(conn) == [{**raw, "budget_month": None, "created_by": "operator"}]


def test_what_the_import_stored_is_listed_and_can_be_set_again(conn):
    insert_row(conn, "transactions", {
        "id": "m1", "account_id": "acc1", "date": date(2026, 2, 10), "time": datetime(2026, 2, 10, 12, 0),
        "amount": Decimal("12.30"), "currency": "UAH", "direction": "expense", "mcc": None,
        "description": "paid cash", "comment": "n1", "source": "manual",
    })
    insert_row(conn, "rulings", {
        "id": "manual:m1", "transaction_id": "m1", "kind": "category",
        "payload": {"category": "food", "subcategory": "cafe", "note": "n1"}, "created_by": "import",
        "created_at": OLD,
    })
    rebuild(conn, today=TODAY)

    assert entries.listing(conn, "manual") == [{**entry(), "budget_month": None, "created_by": "import"}]
    set_(conn, entry())
    assert listed(conn) == [{**entry(), "budget_month": None, "created_by": "operator"}]
    assert_results_are_a_fresh_build(conn)


def test_a_bank_row_and_a_transfer_are_not_listed(conn):
    set_(conn, entry())
    assert [e["key"] for e in entries.listing(conn, "manual")] == ["m1"]


def test_set_over_an_entry_replaces_it_and_undo_goes_both_ways(conn):
    set_(conn, entry())
    first = age(conn)
    set_(conn, OTHER)
    second = documents(conn)
    assert listed(conn) == [{**OTHER, "budget_month": None, "created_by": "operator"}]
    assert len(second[1]) == 1
    undo(conn, 2)
    assert documents(conn) == first
    undo(conn, 3)
    assert documents(conn) == second
    assert_results_are_a_fresh_build(conn)


def test_remove_and_its_undo(conn):
    set_(conn, entry())
    kept = age(conn)
    result = remove(conn)
    assert (result.key, result.after) == ("m1", ())
    assert documents(conn) == (None, [])
    assert row(conn) == {}
    assert_results_are_a_fresh_build(conn)
    undo(conn, 2)
    assert documents(conn) == kept
    undo(conn, 3)
    assert documents(conn) == (None, [])
    assert_results_are_a_fresh_build(conn)


def test_undo_of_the_first_set_leaves_nothing(conn):
    set_(conn, entry())
    undo(conn, 1)
    assert documents(conn) == (None, [])
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- the app's category edit


def edited_in_the_app(conn):
    set_(conn, entry())
    category_edit.set_category(conn, "m1", "misc", None, today=TODAY)


def test_a_category_edited_in_the_app_is_the_entrys_category(conn):
    edited_in_the_app(conn)
    assert listed(conn) == [{**entry(category="misc", subcategory=None), "budget_month": None, "created_by": "operator"}]


def test_set_after_a_category_edit_leaves_one_ruling_and_undo_brings_the_edit_back(conn):
    edited_in_the_app(conn)
    edited = documents(conn)
    set_(conn, entry())
    assert [r["_id"] for r in documents(conn)[1]] == ["manual:m1"]
    undo(conn, 2)
    assert documents(conn) == edited


def test_remove_after_a_category_edit_takes_the_edit_too(conn):
    edited_in_the_app(conn)
    edited = documents(conn)
    remove(conn)
    assert documents(conn) == (None, [])
    undo(conn, 2)
    assert documents(conn) == edited


# ---------------------------------------------------------------- remove while another ruling names it


@pytest.mark.parametrize(("kind", "raw"), [
    ("split", {"transaction": "m1", "parts": [{"amount": "2.00", "category": "misc"}]}),
    ("counted-on", {"transaction": "m1", "date": "2026-02-09"}),
])
def test_an_entry_another_ruling_names_is_not_removed(conn, kind, raw):
    set_(conn, entry())
    change(conn, entries.to_set(conn, kind, raw), today=TODAY)
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, BuildRefused)):
        remove(conn)
    assert everything(conn) == before
    assert_no_dangling_ruling(conn)


def test_undo_of_the_set_is_refused_while_another_ruling_names_it(conn):
    set_(conn, entry())
    change(conn, entries.to_set(conn, "counted-on", {"transaction": "m1", "date": "2026-02-09"}), today=TODAY)
    before = everything(conn)
    with pytest.raises((entries.EntryRefused, BuildRefused)):
        undo(conn, 1)
    assert everything(conn) == before


# ---------------------------------------------------------------- a bank row is never touched


def test_a_bank_row_is_not_replaced(conn):
    set_(conn, entry())
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match=r"\bkey\b|\be1\b"):
        do_set(conn, entry(key="e1"))
    assert everything(conn) == before


def test_a_bank_row_is_not_removed(conn):
    set_(conn, entry())
    before = everything(conn)
    with pytest.raises(entries.EntryRefused):
        remove(conn, "e1")
    assert everything(conn) == before


# ---------------------------------------------------------------- the ledger


@pytest.mark.parametrize(("raw", "amount", "category"), [
    (entry(), "-12.30", "food"), (CASES["income"], "50.00", "Income"),
], ids=["expense", "income"])
def test_a_uah_entry_is_in_the_ledger(conn, raw, amount, category):
    fetch = Fetch()
    set_(conn, raw, fetch)
    found = row(conn)
    assert (found.get("status"), found.get("category"), found.get("budget_month")) == ("kept", category, "2026-02")
    assert money(conn) == (Decimal(amount), Decimal(amount))
    assert (fetch.asked, stored_rates(conn)) == ([], [])
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize(("raw", "amount", "uah"), [
    # 12.34 * 41.4567 = 511.575678, an expense floors to the step of 5
    (usd(), "-12.34", "-510.00"),
    # 12.34 * 41.4567 = 511.575678, an income floors to the step of the account, 1
    (usd(direction="income", category="Income", subcategory=None), "12.34", "511.00"),
], ids=["expense", "income"])
def test_a_usd_entry_converts_at_the_rate_read_for_it(conn, raw, amount, uah):
    set_(conn, raw)
    assert money(conn) == (Decimal(amount), Decimal(uah))
    assert conn.db.transactions.find_one({"_id": "m1"})["currency"] == "USD"
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("raw", [entry(), usd()], ids=["uah", "usd"])
@pytest.mark.parametrize("step", ["set", "remove", "undo"])
def test_preview_equals_the_change_and_writes_nothing(conn, step, raw):
    if step != "set":
        set_(conn, raw)
    propose = {
        "set": lambda: to_set(conn, raw), "remove": lambda: entries.to_remove(conn, "manual", "m1"),
        "undo": lambda: entries.to_undo(conn, 1),
    }[step]
    before = everything(conn)
    previewed = preview(conn, propose(), today=TODAY)
    assert everything(conn) == before
    change(conn, propose(), today=TODAY)
    assert previewed == ledger_effect(before, everything(conn))
    assert (previewed.entries, previewed.months) == (1, ("2026-02",))


# ---------------------------------------------------------------- the rate


def test_the_rate_is_read_before_the_change_and_saved_with_it(conn):
    fetch = Fetch()
    started = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    propose = to_set(conn, usd(), fetch)
    assert (len(fetch.asked), stored_rates(conn)) == (1, [])
    assert "date=20260210" in fetch.asked[0]

    change(conn, propose, today=TODAY)

    assert len(fetch.asked) == 1
    (saved,) = stored_rates(conn)
    assert (saved["_id"], saved["id"], saved["kind"], saved["method"]) == (RATE_ID, RATE_ID, "official", "nbu")
    assert (saved["date"], saved["rate"].to_decimal()) == (datetime(2026, 2, 10), Decimal("41.4567"))
    assert started <= saved["observed_at"] <= datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=1)
    assert store.load_inputs(conn, today=TODAY).fx_rates == (
        FxRate(RATE_ID, date(2026, 2, 10), Decimal("41.4567"), "official", "nbu"),)


def test_a_dry_run_reads_the_rate_and_saves_nothing(conn):
    fetch, before = Fetch(), everything(conn)
    previewed = preview(conn, to_set(conn, usd(), fetch), today=TODAY)
    assert (len(fetch.asked), previewed.entries, previewed.months) == (1, 1, ("2026-02",))
    assert everything(conn) == before


def test_a_stored_official_rate_is_not_read_again(conn):
    plant_rate(conn, "40")
    fetch = Fetch()
    set_(conn, usd(), fetch)
    # 12.34 * 40 = 493.6
    assert (fetch.asked, money(conn)[1]) == ([], Decimal("-490.00"))
    assert len(stored_rates(conn)) == 1


def test_a_second_entry_of_the_date_reads_no_rate(conn):
    fetch = Fetch()
    set_(conn, usd(), fetch)
    set_(conn, usd(key="m2"), fetch)
    assert (len(fetch.asked), len(stored_rates(conn))) == (1, 1)


@pytest.mark.parametrize(("kind", "day"), [("sell", 10), ("effective", 10), ("midpoint", 10), ("official", 9)])
def test_another_kind_or_date_does_not_stand_in_for_the_rate(conn, kind, day):
    plant_rate(conn, "40", kind, day)
    fetch = Fetch()
    set_(conn, usd(), fetch)
    assert len(fetch.asked) == 1
    assert conn.db.fx_rates.find_one({"_id": RATE_ID}) is not None
    # an expense converts at sell when the date has one, else at official
    assert money(conn)[1] == Decimal("-490.00" if (kind, day) == ("sell", 10) else "-510.00")


@pytest.mark.parametrize("step", ["undo", "remove"])
def test_the_rate_stays_when_the_entry_goes(conn, step):
    set_(conn, usd())
    saved = stored_rates(conn)
    undo(conn, 1) if step == "undo" else remove(conn)
    assert documents(conn) == (None, [])
    assert len(saved) == 1 and stored_rates(conn) == saved
    assert_results_are_a_fresh_build(conn)


def assert_nothing_happens(conn, raw, fetch, errors=REFUSALS):
    before = everything(conn)
    with pytest.raises(errors) as refused:
        do_set(conn, raw, fetch)
    assert everything(conn) == before
    return str(refused.value)


def no_answer(url: str) -> bytes:
    raise urllib.error.URLError("no route")


@pytest.mark.parametrize("fetch", [
    no_answer, lambda url: b"[]", lambda url: b"not json", Fetch("0"), Fetch("-1"), Fetch('"41"'),
    lambda url: b'[{"cc": "USD", "rate": 41.5, "exchangedate": "09.02.2026"}]',
], ids=["network", "no-row", "broken-json", "zero", "negative", "text", "other-date"])
def test_no_rate_from_nbu_writes_nothing(conn, fetch):
    said = assert_nothing_happens(conn, usd(description="SECRETTEXT"), fetch)
    assert DAY in said and "SECRETTEXT" not in said and "12.34" not in said


def test_a_dry_run_with_no_rate_is_refused(conn):
    before = everything(conn)
    with pytest.raises(REFUSALS, match=DAY):
        preview(conn, to_set(conn, usd(), no_answer), today=TODAY)
    assert everything(conn) == before


def test_the_default_fetch_is_the_one_of_rates(conn, monkeypatch):
    opened = []

    def urlopen(*args, **kwargs):
        opened.append(args)
        raise urllib.error.URLError("blocked")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    before = everything(conn)
    with pytest.raises(REFUSALS, match=DAY):
        change(conn, entries.to_set(conn, "manual", usd()), today=TODAY)
    assert len(opened) == 1 and everything(conn) == before


@pytest.mark.parametrize("run", [change, preview], ids=["change", "preview"])
def test_a_rate_that_is_gone_before_the_change_is_refused_with_the_date(conn, run):
    plant_rate(conn)
    fetch = Fetch()
    propose = to_set(conn, usd(), fetch)
    conn.db.fx_rates.delete_many({})
    before = everything(conn)
    with pytest.raises(REFUSALS, match=DAY):
        run(conn, propose, today=TODAY)
    assert fetch.asked == [] and everything(conn) == before


def test_a_rate_saved_by_another_between_the_read_and_the_change_wins(conn):
    fetch = Fetch()
    propose = to_set(conn, usd(), fetch)
    plant_rate(conn, "40")

    change(conn, propose, today=TODAY)

    assert [(r["_id"], r["rate"].to_decimal()) for r in stored_rates(conn)] == [(RATE_ID, Decimal(40))]
    assert money(conn)[1] == Decimal("-490.00")
    assert_results_are_a_fresh_build(conn)


def test_two_writers_of_one_date_save_one_rate(conn):
    mine, calls = to_set(conn, usd(), Fetch()), []

    def propose(inputs):
        calls.append(1)
        proposed = mine(inputs)
        if len(calls) == 1:
            set_(conn, usd(key="m2"), Fetch("40"))
        return proposed

    change(conn, propose, today=TODAY)

    assert len(calls) == 2
    assert [r["rate"].to_decimal() for r in stored_rates(conn)] == [Decimal(40)]
    assert money(conn, "m1")[1] == money(conn, "m2")[1] == Decimal("-490.00")
    assert_results_are_a_fresh_build(conn)


def test_a_change_the_store_refuses_saves_no_rate(conn, monkeypatch):
    fetch, before = Fetch(), everything(conn)

    def refuse(*args, **kwargs):
        raise StoreRefused("refused_by_test")

    monkeypatch.setattr(mongo, "check_inputs", refuse)
    with pytest.raises(StoreRefused, match="refused_by_test"):
        do_set(conn, usd(), fetch)
    assert len(fetch.asked) == 1 and everything(conn) == before


# ---------------------------------------------------------------- bad input


REQUIRED = ("key", "date", "account", "amount", "direction", "category", "description", "note")


@pytest.mark.parametrize("field", REQUIRED)
def test_a_missing_field_is_refused(conn, field):
    raw = {k: v for k, v in entry().items() if k != field}
    assert field in assert_nothing_happens(conn, raw, Fetch(), entries.EntryRefused)


def test_an_entry_without_a_subcategory_field_is_accepted(conn):
    set_(conn, {k: v for k, v in entry().items() if k != "subcategory"})
    assert listed(conn)[0]["subcategory"] is None


@pytest.mark.parametrize(("field", "value"), [
    ("key", 5), ("date", 20260210), ("account", 5), ("amount", 12.3), ("amount", 12), ("direction", 1),
    ("category", 5), ("subcategory", 5), ("description", 5), ("note", 5),
    ("date", "2026-02-30"), ("date", "20260210"), ("amount", "0"), ("amount", "-12.30"), ("amount", "1.234"),
    ("amount", "NaN"), ("amount", "ten"), ("direction", "out"), ("direction", "reimbursement"),
    ("account", "nobody"), ("category", "nothing"), ("subcategory", "bar"), ("colour", "red"),
])
def test_a_bad_field_is_refused(conn, field, value):
    said = assert_nothing_happens(conn, entry(**{field: value}), Fetch(), entries.EntryRefused)
    assert field in said


def test_a_usd_entry_with_a_bad_category_writes_nothing(conn):
    assert_nothing_happens(conn, usd(category="nothing"), Fetch(), entries.EntryRefused)


def test_an_entry_that_is_not_an_object_is_refused(conn):
    assert "object" in assert_nothing_happens(conn, ["x"], Fetch(), entries.EntryRefused)


@pytest.mark.parametrize("changes", [
    {"date": "2025-12-01"},
    {"account": "off"},
    {"account": "alice"},
    {"account": "inc", "direction": "income", "category": "Income", "subcategory": None},
], ids=["before-the-first-cycle", "not-included", "debt-account", "income-account-with-no-month"])
def test_what_the_build_does_not_keep_is_refused(conn, changes):
    raw = entry(amount="9876.54", description="SECRETTEXT", note="SECRETTEXT", **changes)
    said = assert_nothing_happens(conn, raw, Fetch(), (entries.EntryRefused, BuildRefused))
    assert "SECRETTEXT" not in said and "9876" not in said


@pytest.mark.parametrize("field", ["date", "amount", "direction"])
def test_a_refusal_never_shows_an_amount_or_a_description(conn, field):
    raw = entry(description="SECRETTEXT", note="SECRETTEXT", amount="987654.32") | {field: "987654.321"}
    said = assert_nothing_happens(conn, raw, Fetch(), entries.EntryRefused)
    assert "SECRETTEXT" not in said and "987654" not in said


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_with_calendar_months_entries_set_month_is_refused(conn):
    put_settings(conn, by_calendar("2026-01"))
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match=re.escape(CALENDAR_MESSAGE)):
        change(conn, entries.to_set(conn, "month", {"transaction": "pay2", "budget_month": "2026-02"}), today=TODAY)
    assert everything(conn) == before


def test_with_calendar_months_a_manual_income_is_not_given_a_month(conn):
    put_settings(conn, by_calendar("2026-01"))
    before = everything(conn)
    raw = entry(account="inc", direction="income", category="Income", subcategory=None, budget_month="2026-02")
    with pytest.raises(entries.EntryRefused, match=re.escape(CALENDAR_MESSAGE)):
        do_set(conn, raw)
    assert everything(conn) == before


def test_with_a_base_of_usd_a_manual_entry_asks_for_no_rate(store_conn):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account("usd", currency="USD"),), transactions=(), rules=(),
        rulings=(), categories=("food",), fx_rates=(), category_colours={})
    put_settings(store_conn, in_currency("USD"))
    fetch = Fetch()
    do_set(store_conn, usd(subcategory=None), fetch)
    assert fetch.asked == []
    assert store_conn.db.transactions.count_documents({"_id": "m1"}) == 1


def test_with_calendar_months_a_manual_income_needs_no_month(conn):
    put_settings(conn, by_calendar("2026-01"))
    do_set(conn, entry(account="inc", direction="income", category="Income", subcategory=None))
    assert conn.db.rulings.count_documents({"_id": "attribute:m1"}) == 0
    assert conn.db.ledger_entries.find_one({"transaction_id": "m1"})["status"] == "kept"
