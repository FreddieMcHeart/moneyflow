"""MF-44/T1: record, undo and listing of cash edits on a real store. Synthetic data only.

Seed: January 2026 cycle from 5 January (income account "inc"), cash account "cash" from 1 January holding 1000.00,
a bank card "acc1", categories with the declared pair Food / Cafe. Today is 2026-01-31.
"""

import dataclasses
import re
from datetime import date, datetime
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.core import build as core_build
from moneyflow.core.model import BuildRefused, CashEdit
from moneyflow.services import cash_edits, queries, transfers
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.core._builders import TODAY, account, attribute_ruling, exclude_ruling, owner, tx

D = Decimal
CATEGORIES = ("Credit", "Debts", "Food", "Income", "Investments")


def seed(conn, *, opening="1000.00", categories=CATEGORIES, cash=True, cash_from=date(2026, 1, 1), extra_tx=(),
         extra_rulings=()):
    accounts = [account("acc1"), account("inc", role="income")]
    if cash:
        accounts.append(dataclasses.replace(
            account("cash", kind="cash", cash_from=cash_from), cash_opening=D(opening)))
    salary = tx("salary", account_id="inc", direction="income", amount="500.00", day=5, hour=9)
    rulings = (attribute_ruling("salary", "2026-01"), *extra_rulings)
    store.replace_imported(
        conn, owners=(owner(),), accounts=tuple(accounts), transactions=(salary, *extra_tx), rules=(),
        rulings=tuple(dataclasses.replace(r, created_by="import") for r in rulings),
        categories=categories, fx_rates=(), category_colours={})
    if "Food" in categories and not conn.db.subcategories.count_documents({"_id": "Food|Cafe"}):
        store.add_subcategory(conn, "Food", "Cafe")
    rebuild(conn, today=TODAY)


def call(conn, counted, expected="1000.00", kind="correction", category=None, subcategory=None, *, day=20,
         today=TODAY):
    return cash_edits.record(
        conn, counted=D(counted), expected=D(expected), kind=kind, category=category, subcategory=subcategory,
        today=today, now=datetime(2026, 1, day, 14, 30, 5, 123456))


def made(conn, *args, **kwargs) -> CashEdit:
    result = call(conn, *args, **kwargs)
    assert isinstance(result, CashEdit), f"record returned {result!r}"
    return result


def cash_now(conn):
    return queries.month_summary(conn, None, today=TODAY).cash_in_hand


def stored(conn):
    return store.load_inputs(conn, today=TODAY).cash_edits


def numbers(conn):
    return cash_now(conn), store.load_ledger(conn), queries.month_summary(conn, None, today=TODAY)


@pytest.fixture
def seeded(store_conn):
    seed(store_conn)
    return store_conn


# ---------------------------------------------------------------- record


@pytest.mark.parametrize("kind,counted,difference,category,subcategory,row", [
    ("spending", "700.00", "-300.00", "Food", "Cafe", ("kept", "expense", "Food", "Cafe", D("-300.00"))),
    ("income", "1300.00", "300.00", None, None, ("kept", "income", "Income", None, D("300.00"))),
    ("correction", "700.00", "-300.00", None, None, None),
])
def test_record_returns_stores_and_moves_the_numbers(seeded, kind, counted, difference, category, subcategory, row):
    edit = made(seeded, counted, "1000.00", kind, category, subcategory, today=TODAY, day=20)
    assert re.fullmatch(r"[0-9a-f]{32}", edit.id)
    assert edit == CashEdit(
        id=edit.id, date=TODAY, time=datetime(2026, 1, 31, 14, 30, 5, 123000), kind=kind, difference=D(difference),
        counted=D(counted), category="Income" if kind == "income" else category, subcategory=subcategory,
        created_at=datetime(2026, 1, 20, 14, 30, 5, 123000))
    assert stored(seeded) == (edit,)
    assert cash_now(seeded) == D(counted)
    rows = [(e.status, e.direction, e.category, e.subcategory, e.amount)
            for e in store.load_ledger(seeded) if e.transaction_id == f"cash-edit:{edit.id}"]
    assert rows == ([] if row is None else [row])


def test_record_takes_a_typed_zero(seeded):
    edit = made(seeded, "0", "1000.00", "spending", "Food")
    assert (edit.difference, edit.counted, cash_now(seeded)) == (D("-1000.00"), D(0), D(0))


def _refused(conn, error, message, *args, **kwargs):
    with pytest.raises(error) as refusal:
        call(conn, *args, **kwargs)
    assert str(refusal.value) == message
    assert conn.db.cash_edits.count_documents({}) == 0


BAD = cash_edits.BadRequest


def test_record_takes_an_undeclared_subcategory_a_plan_line_uses(seeded):
    store.set_plan_amount(seeded, "2026-01", "Food", "Lunch", "UAH", D("10.00"))
    edit = made(seeded, "700.00", "1000.00", "spending", "Food", "Lunch")
    assert (edit.category, edit.subcategory, cash_now(seeded)) == ("Food", "Lunch", D("700.00"))


@pytest.mark.parametrize("error,message,args", [
    (cash_edits.Stale, "cash in hand is now 1000.00", ("700.00", "999.00")),
    (BAD, "no difference to save", ("1000.00",)),
    (BAD, "spending needs less cash than the app shows", ("1300.00", "1000.00", "spending", "Food")),
    (BAD, "income needs more cash than the app shows", ("700.00", "1000.00", "income")),
    (BAD, "spending needs a category", ("700.00", "1000.00", "spending")),
    (BAD, "Income can't be used for cash spending", ("700.00", "1000.00", "spending", "Income")),
    (BAD, "Debts can't be used for cash spending", ("700.00", "1000.00", "spending", "Debts")),
    (BAD, "Investments can't be used for cash spending", ("700.00", "1000.00", "spending", "Investments")),
    (BAD, "Credit can't be used for cash spending", ("700.00", "1000.00", "spending", "Credit")),
    (BAD, "unknown category Nope", ("700.00", "1000.00", "spending", "Nope")),
    (BAD, "unknown subcategory Nope", ("700.00", "1000.00", "spending", "Food", "Nope")),
    (BAD, "income takes no category", ("1300.00", "1000.00", "income", "Food")),
    (BAD, "correction takes no category", ("700.00", "1000.00", "correction", "Food")),
    (BAD, "correction takes no category", ("700.00", "1000.00", "correction", None, "Cafe")),
], ids=["stale", "no-difference", "spending-more", "income-less", "no-category", "Income", "Debts", "Investments",
        "Credit", "unknown-category", "unknown-subcategory", "income-category", "correction-category",
        "correction-subcategory"])
def test_record_refuses_with_its_message_and_stores_nothing(seeded, error, message, args):
    _refused(seeded, error, message, *args)


def test_an_income_without_the_income_category_is_refused(store_conn):
    seed(store_conn, categories=("Debts", "Food"))
    _refused(store_conn, BuildRefused, "no category Income", "1300.00", "1000.00", "income")


@pytest.mark.parametrize("account_kw", [{"cash": False}, {"cash_from": date(2026, 2, 1)}],
                         ids=["no-cash-account", "cash-starts-later"])
def test_record_without_a_usable_cash_account_is_refused(store_conn, account_kw):
    seed(store_conn, **account_kw)
    _refused(store_conn, BuildRefused, "no cash account to edit", "700.00")


def test_a_build_that_refuses_before_the_write_stores_nothing(seeded, monkeypatch):
    def refuse(inputs):
        raise BuildRefused("the build refuses", None)

    monkeypatch.setattr(core_build, "build", refuse)
    _refused(seeded, BuildRefused, "the build refuses", "700.00")


def test_record_builds_with_the_new_edit_before_it_writes(seeded, monkeypatch):
    real = core_build.build

    def refuse_an_edit(inputs):
        if inputs.cash_edits:
            raise BuildRefused("the build refuses this edit", None)
        return real(inputs)

    monkeypatch.setattr(core_build, "build", refuse_an_edit)
    _refused(seeded, BuildRefused, "the build refuses this edit", "700.00")


def test_undo_builds_without_the_edit_before_it_deletes(seeded, monkeypatch):
    edit = made(seeded, "700.00")
    real = core_build.build

    def refuse_no_edits(inputs):
        if not inputs.cash_edits:
            raise BuildRefused("the build needs the edit", None)
        return real(inputs)

    monkeypatch.setattr(core_build, "build", refuse_no_edits)
    with pytest.raises(BuildRefused, match="the build needs the edit"):
        cash_edits.undo(seeded, edit.id, today=TODAY)
    assert stored(seeded) == (edit,)


def test_a_second_edit_on_the_same_day_starts_from_the_first_ones_result(seeded):
    made(seeded, "700.00")
    second = made(seeded, "500.00", "700.00")
    assert (second.difference, cash_now(seeded), len(stored(seeded))) == (D("-200.00"), D("500.00"), 2)


# ---------------------------------------------------------------- undo and listing


@pytest.mark.parametrize("kind,counted,category", [
    ("spending", "700.00", "Food"), ("income", "1300.00", None), ("correction", "700.00", None)])
def test_undo_of_the_latest_edit_restores_every_number(seeded, kind, counted, category):
    before = numbers(seeded)
    edit = made(seeded, counted, "1000.00", kind, category)
    cash_edits.undo(seeded, edit.id, today=TODAY)
    assert numbers(seeded) == before
    assert stored(seeded) == ()


def test_undo_of_an_older_edit_takes_back_only_its_own_difference(seeded):
    older = made(seeded, "700.00", "1000.00", "spending", "Food")
    newer = made(seeded, "500.00", "700.00", day=21)
    cash_edits.undo(seeded, older.id, today=TODAY)
    assert cash_now(seeded) == D("800.00")
    assert stored(seeded) == (newer,)


def test_undo_of_an_unknown_id_is_no_such_cash_edit(seeded):
    with pytest.raises(cash_edits.NoSuchCashEdit):
        cash_edits.undo(seeded, "nope", today=TODAY)


@pytest.mark.parametrize("kind", ["spending", "correction"])
@pytest.mark.parametrize("deposit_day", [20, 25], ids=["same-day", "later-day"])
def test_a_cash_deposit_imported_after_the_edit_takes_cash_to_zero(store_conn, kind, deposit_day):
    seed(store_conn, opening="2000.00")
    made(store_conn, "300.00", "2000.00", kind, "Food" if kind == "spending" else None, day=20,
         today=date(2026, 1, 20))
    assert cash_now(store_conn) == D("300.00")
    deposit = tx("deposit", account_id="acc1", direction="income", amount="300.00", day=deposit_day, hour=18)
    seed(store_conn, opening="2000.00", extra_tx=(deposit,),
         extra_rulings=(exclude_ruling("g-deposit", "deposit", "cash-deposit"),))
    assert cash_now(store_conn) == D(0)


def test_listing_is_latest_first_by_created_at_then_id(seeded):
    first = made(seeded, "900.00", "1000.00", day=10)
    second = made(seeded, "800.00", "900.00", day=12)
    third = made(seeded, "700.00", "800.00", day=11)
    assert cash_edits.listing(seeded, today=TODAY) == [second, third, first]


def test_listing_breaks_a_created_at_tie_by_id_descending(seeded):
    ids = [made(seeded, "900.00", "1000.00").id, made(seeded, "800.00", "900.00").id]
    assert [e.id for e in cash_edits.listing(seeded, today=TODAY)] == sorted(ids, reverse=True)


# ---------------------------------------------------------------- MF-46/T4: the number of the Accounts page


def _page_cash(conn):
    return next(r["balance"] for r in transfers.accounts(conn, today=TODAY)["accounts"] if r["id"] == "cash")


def test_the_page_number_is_taken_and_an_older_one_is_stale(seeded):
    shown = _page_cash(seeded)
    made(seeded, "700.00", str(shown))
    with pytest.raises(cash_edits.Stale) as stale:
        call(seeded, "600.00", str(shown))
    assert str(stale.value) == "cash in hand is now 700.00"


def test_cash_in_hand_is_the_number_of_the_page(seeded):
    made(seeded, "700.00")
    assert transfers.cash_in_hand(seeded, today=TODAY) == _page_cash(seeded) == D("700.00")


def test_an_edit_is_compared_with_the_number_the_page_reads_from_the_stored_totals(seeded):
    # a stored total that differs from a fresh build tells which of the two the edit is compared with
    day = {"date": datetime(2026, 1, 9), "amount": Decimal128("-25.00")}
    seeded.db.account_totals.update_one({"_id": "cash"}, {"$set": {"days": [day]}})
    assert _page_cash(seeded) == D("975.00")
    assert made(seeded, "700.00", "975.00").difference == D("-275.00")
