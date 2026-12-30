"""Preview, save, change and remove the month of a salary (MF-52/T2). Mock data only.

January 2026 starts with the salary "jan" on 01-05. "s" (01-28, 4 days before the 1st of February) and "b" (02-12) are
salaries that wait: they are in no month, so they are not among the moved. Today is 03-31. Expenses: e1 01-10, e2 01-29, e3 01-30, e4 02-02, e5 02-10.
"""

import dataclasses
from datetime import date
from decimal import Decimal

import pytest

from moneyflow.core.model import BuildRefused
from moneyflow.services import salary
from moneyflow.services.rebuild import rebuild
from moneyflow.services.salary import Effect, Previous
from moneyflow.storage import store
from tests.core._builders import account, attribute_ruling, owner, tx
from tests.services.not_counted_seed import plant_ruling
from tests.settings_helpers import by_calendar, put_settings

TODAY = date(2026, 3, 31)
OWNER = "owner@example.com"
FEB = "2026-02"


def _salary(id, month, day):
    return tx(id, account_id="inc", direction="income", amount="500.00", month=month, day=day, hour=9)


def seed(conn):
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account("acc1"), account("inc", role="income")),
        transactions=(
            _salary("jan", 1, 5), _salary("s", 1, 28), _salary("b", 2, 12),
            tx("e1", month=1, day=10), tx("e2", month=1, day=29), tx("e3", month=1, day=30),
            tx("e4", month=2, day=2), tx("e5", month=2, day=10),
            tx("gift", direction="income", month=1, day=11), tx("fee", account_id="inc", month=1, day=12)),
        rules=(), rulings=(dataclasses.replace(attribute_ruling("jan", "2026-01"), created_by="import"),),
        categories=("food", "misc"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)


@pytest.fixture
def seeded(store_conn):
    seed(store_conn)
    return store_conn


def everything(conn):
    """Every collection, the version included."""
    return {
        name: sorted(conn.db[name].find(), key=lambda d: str(d["_id"]))
        for name in sorted(conn.db.list_collection_names())
    }


def _save(conn, transaction_id="s", month=FEB, start=date(2026, 1, 28)):
    return salary.save(conn, transaction_id, month, start, today=TODAY)


def _months(conn):
    return {e.transaction_id: e.budget_month for e in store.load_ledger(conn)}


def _cycle(conn, month):
    return next(c for c in store.load_cycles(conn) if c.budget_month == month)


def _rulings(conn, transaction_id):
    return {
        d["_id"]: (d["payload"], d["created_by"])
        for d in conn.db.rulings.find({"transaction_id": transaction_id, "kind": {"$in": ["attribute", "counted_on"]}})
    }


def _answer(month, day=None, transaction_id="s"):
    found = {f"attribute:{transaction_id}": ({"budget_month": month}, "operator")}
    if day is not None:
        found[f"counted_on:{transaction_id}"] = ({"date": day, "part": None}, "operator")
    return found


# ---------------------------------------------------------------- read


def test_a_waiting_salary_is_read_with_the_months_to_choose_from(seeded):
    assert salary.read(seeded, "s") == salary.Salary(
        "s", date(2026, 1, 28), Decimal("500.00"), "UAH", Decimal("500.00"), "shop", None, None,
        ("2025-12", "2026-01", "2026-02"), "2026-02")


def test_an_answered_salary_is_read_with_its_month_and_stored_day(seeded):
    _save(seeded, start=date(2026, 2, 1))
    got = salary.read(seeded, "s")
    assert (got.month, got.start, got.months, got.suggested_month) == (
        FEB, date(2026, 2, 1), ("2025-12", "2026-01", "2026-02", "2026-03"), FEB)


# ---------------------------------------------------------------- preview and save


CAME = Effect(FEB, date(2026, 1, 28), date(2026, 1, 28), True, Previous("2026-01", date(2026, 1, 27)), 4, FEB)
FIRST = Effect(FEB, date(2026, 2, 1), date(2026, 2, 1), True, Previous("2026-01", date(2026, 1, 31)), 2, FEB)
SECOND_INCOME = Effect(FEB, date(2026, 2, 12), date(2026, 1, 28), False, Previous("2026-01", date(2026, 1, 27)), 0, FEB)
CASES = {
    "the-own-day": ((), "s", date(2026, 1, 28), CAME),
    "the-1st": ((), "s", date(2026, 2, 1), FIRST),
    "a-second-income": ((("s", date(2026, 1, 28)),), "b", date(2026, 2, 12), SECOND_INCOME),
}


@pytest.mark.parametrize("case", CASES)
def test_the_preview_equals_the_save_and_the_stored_ledger(seeded, case):
    first, transaction_id, start, expected = CASES[case]
    for other, day in first:
        _save(seeded, other, start=day)
    old = _months(seeded)
    assert salary.preview(seeded, transaction_id, FEB, start, today=TODAY) == expected
    assert _save(seeded, transaction_id, start=start) == expected
    new = _months(seeded)
    assert sum(old[i] != new[i] for i in old if i != transaction_id) == expected.moved
    assert _cycle(seeded, FEB).start == expected.month_start
    assert _cycle(seeded, "2026-01").end == expected.previous.end


def test_moved_counts_a_split_transaction_once(seeded):
    for n, amount in ((1, "4.00"), (2, "6.00")):
        plant_ruling(seeded, f"split:e4:{n}", "e4", "split",
                     {"amount": amount, "category": "food", "subcategory": None, "label": None, "date": None})
    rebuild(seeded, today=TODAY)
    assert _save(seeded, start=date(2026, 2, 1)).moved == 2


def test_a_preview_with_no_start_takes_the_suggested_one(seeded):
    assert salary.preview(seeded, "s", FEB, None, today=TODAY) == FIRST


def test_a_preview_of_an_answered_salary_with_no_start_takes_the_stored_day(seeded):
    _save(seeded, start=date(2026, 1, 31))
    assert salary.preview(seeded, "s", FEB, None, today=TODAY).start == date(2026, 1, 31)


def test_a_preview_writes_nothing(seeded):
    before = everything(seeded)
    assert salary.preview(seeded, "s", FEB, date(2026, 2, 1), today=TODAY) == FIRST
    assert everything(seeded) == before


def test_a_preview_of_a_removal_writes_nothing_and_equals_the_removal(seeded):
    _save(seeded)
    before = everything(seeded)
    expected = Effect(FEB, None, None, True, Previous("2026-01", None), 4, None)
    got = salary.preview_removal(seeded, "s", today=TODAY)
    assert dataclasses.replace(got, start_changes=True) == expected  # start_changes of a gone month: not specified
    assert everything(seeded) == before
    assert salary.remove(seeded, "s", today=TODAY) == got


def test_removing_a_second_income_keeps_the_month_and_its_start(seeded):
    _save(seeded)
    _save(seeded, "b", start=date(2026, 2, 12))
    assert salary.remove(seeded, "b", today=TODAY) == Effect(
        FEB, None, date(2026, 1, 28), False, Previous("2026-01", date(2026, 1, 27)), 0, None)


# ---------------------------------------------------------------- the month the money is counted in (MF-52/T3)


def test_counted_month_is_the_chosen_month(seeded):
    got = _save(seeded)
    assert _months(seeded)["s"] == FEB
    assert got.counted_month == FEB


def test_counted_month_is_a_later_month_when_the_start_day_lies_in_it(seeded):
    _save(seeded, "b", start=date(2026, 2, 12))
    got = _save(seeded, month="2026-01", start=date(2026, 2, 15))
    assert (got.month, _months(seeded)["s"]) == ("2026-01", FEB)
    assert got.counted_month == FEB


def test_counted_month_of_a_removal_is_null(seeded):
    _save(seeded)
    assert salary.preview_removal(seeded, "s", today=TODAY).counted_month is None
    assert salary.remove(seeded, "s", today=TODAY).counted_month is None


def test_the_preview_has_the_counted_month_of_the_save(seeded):
    _save(seeded, "b", start=date(2026, 2, 12))
    previewed = salary.preview(seeded, "s", "2026-01", date(2026, 2, 15), today=TODAY)
    saved = _save(seeded, month="2026-01", start=date(2026, 2, 15))
    assert previewed == saved
    assert previewed.counted_month == FEB


# ---------------------------------------------------------------- what is stored


def test_the_own_day_stores_the_month_alone(seeded):
    _save(seeded)
    assert _rulings(seeded, "s") == _answer(FEB)


def test_another_day_is_stored_as_counted_on(seeded):
    _save(seeded, start=date(2026, 2, 1))
    assert _rulings(seeded, "s") == _answer(FEB, "2026-02-01")


def test_going_back_to_the_own_day_deletes_counted_on(seeded):
    _save(seeded, start=date(2026, 2, 1))
    assert _rulings(seeded, "s") == _answer(FEB, "2026-02-01")
    _save(seeded)
    assert _rulings(seeded, "s") == _answer(FEB)


def test_a_removal_deletes_the_month_and_the_day(seeded):
    _save(seeded, start=date(2026, 2, 1))
    assert _rulings(seeded, "s") == _answer(FEB, "2026-02-01")
    salary.remove(seeded, "s", today=TODAY)
    assert _rulings(seeded, "s") == {}


def test_saving_the_stored_answer_again_adds_nothing(seeded):
    _save(seeded, start=date(2026, 2, 1))
    rulings, history = everything(seeded)["rulings"], list(seeded.db.ruling_changes.find())
    assert len(history) == 1
    assert _save(seeded, start=date(2026, 2, 1)).moved == 0
    assert (everything(seeded)["rulings"], list(seeded.db.ruling_changes.find())) == (rulings, history)


def _fresh(conn):
    for name in conn.db.list_collection_names():
        conn.db[name].delete_many({})
    seed(conn)


def test_a_save_and_a_change_equal_a_direct_first_answer(seeded):
    start = store.load_results(seeded)
    _save(seeded, start=date(2026, 2, 1))
    _save(seeded)
    changed, rulings = store.load_results(seeded), _rulings(seeded, "s")
    _fresh(seeded)
    _save(seeded)
    assert store.same_results(changed, store.load_results(seeded))
    assert rulings == _rulings(seeded, "s") == _answer(FEB)
    assert not store.same_results(start, changed)


def test_a_save_and_a_removal_equal_the_start(seeded):
    start = store.load_results(seeded)
    _save(seeded, start=date(2026, 2, 1))
    assert not store.same_results(start, store.load_results(seeded))
    salary.remove(seeded, "s", today=TODAY)
    assert store.same_results(start, store.load_results(seeded))


def test_undo_puts_back_a_stored_third_day(seeded):
    _save(seeded, start=date(2026, 1, 31))
    before, rulings = store.load_results(seeded), _rulings(seeded, "s")
    assert rulings == _answer(FEB, "2026-01-31")
    _save(seeded, start=date(2026, 2, 1))
    assert not store.same_results(before, store.load_results(seeded))
    _save(seeded, start=date(2026, 1, 31))
    assert store.same_results(before, store.load_results(seeded))
    assert _rulings(seeded, "s") == rulings


# ---------------------------------------------------------------- who


def _who(url, *, then):
    """Save as the owner, change as the owner, or remove, as `then` says; the history of both collections."""
    with store.connect(url, OWNER) as conn:
        _save(conn)
        if then == "change":
            _save(conn, start=date(2026, 2, 1))
        if then == "remove":
            salary.remove(conn, "s", today=TODAY)
        history = [(c.old, c.new, c.who) for c in store.load_ruling_changes(conn, "s")]
        records = [(r["action"], r["target"], r["who"]) for r in conn.db.changes.find().sort("_id", 1)]
    return history, records


OWN = {"budget_month": FEB, "start": "2026-01-28"}
ON_THE_1ST = {"budget_month": FEB, "start": "2026-02-01"}


@pytest.mark.parametrize(("then", "history"), [
    (None, [(None, OWN)]),
    ("change", [(None, OWN), (OWN, ON_THE_1ST)]),
    ("remove", [(None, OWN), (OWN, None)]),
], ids=["save", "change", "remove"])
def test_who_is_stored_in_both_histories(seeded, store_url, then, history):
    got, records = _who(store_url, then=then)
    assert got == [(old, new, OWNER) for old, new in history]
    assert records == [("transaction.month", "s", OWNER)] * len(history)


# ---------------------------------------------------------------- refusals: nothing written


def _refused(conn, error, match, call):
    before = everything(conn)
    with pytest.raises(error, match=match):
        call()
    assert everything(conn) == before


CALLS = {
    "preview": lambda c, i, month: salary.preview(c, i, month, date(2026, 1, 28), today=TODAY),
    "save": lambda c, i, month: salary.save(c, i, month, date(2026, 1, 28), today=TODAY),
}


@pytest.mark.parametrize("call", CALLS)
def test_months_out_of_order_are_refused(seeded, call):
    _refused(seeded, BuildRefused, "would start on", lambda: CALLS[call](seeded, "s", "2025-12"))


@pytest.mark.parametrize("call", CALLS)
def test_a_month_outside_the_list_is_refused(seeded, call):
    _refused(seeded, salary.MonthNotOffered, None, lambda: CALLS[call](seeded, "s", "2026-07"))


@pytest.mark.parametrize("call", [salary.remove, salary.preview_removal], ids=["remove", "preview"])
def test_the_only_month_cannot_be_removed(seeded, call):
    _refused(seeded, Exception, "this is the only month, it can't be removed",
             lambda: call(seeded, "jan", today=TODAY))


@pytest.mark.parametrize("call", [salary.remove, salary.preview_removal], ids=["remove", "preview"])
def test_a_removal_with_no_answer_is_refused(seeded, call):
    _refused(seeded, salary.NoAnswer, None, lambda: call(seeded, "s", today=TODAY))


@pytest.mark.parametrize("transaction_id", ["e1", "gift", "fee"], ids=["expense", "other-account", "income-account-expense"])
@pytest.mark.parametrize("call", CALLS)
def test_a_row_that_is_not_a_salary_is_refused(seeded, call, transaction_id):
    _refused(seeded, salary.NotASalary, None, lambda: CALLS[call](seeded, transaction_id, FEB))


def test_a_row_that_is_not_a_salary_cannot_be_read(seeded):
    _refused(seeded, salary.NotASalary, None, lambda: salary.read(seeded, "e1"))


@pytest.mark.parametrize("call", CALLS)
def test_an_excluded_salary_is_refused(seeded, call):
    plant_ruling(seeded, "x", "s", "exclude", {"reason": "hold", "note": None})
    rebuild(seeded, today=TODAY)
    _refused(seeded, salary.NotASalary, None, lambda: CALLS[call](seeded, "s", FEB))


@pytest.mark.parametrize("call", CALLS)
def test_a_split_salary_is_refused(seeded, call):
    for n, amount in ((1, "100.00"), (2, "400.00")):
        plant_ruling(seeded, f"split:s:{n}", "s", "split",
                     {"amount": amount, "category": "food", "subcategory": None, "label": None, "date": None})
    rebuild(seeded, today=TODAY)
    _refused(seeded, Exception, "change it with the entries command", lambda: CALLS[call](seeded, "s", FEB))


UNKNOWN = {
    "read": lambda c: salary.read(c, "nope"),
    "preview": lambda c: CALLS["preview"](c, "nope", FEB),
    "preview-removal": lambda c: salary.preview_removal(c, "nope", today=TODAY),
    "save": lambda c: CALLS["save"](c, "nope", FEB),
    "remove": lambda c: salary.remove(c, "nope", today=TODAY),
}


@pytest.mark.parametrize("call", UNKNOWN)
def test_an_unknown_transaction_is_refused(seeded, call):
    _refused(seeded, store.NoSuchTransaction, None, lambda: UNKNOWN[call](seeded))


# ---------------------------------------------------------------- calendar months (MF-50/T3)

@pytest.mark.parametrize("call", [
    lambda conn: salary.read(conn, "s"),
    lambda conn: salary.preview(conn, "s", FEB, date(2026, 2, 1), today=TODAY),
    lambda conn: salary.save(conn, "s", FEB, date(2026, 2, 1), today=TODAY),
    lambda conn: salary.remove(conn, "s", today=TODAY),
], ids=["read", "preview", "set", "remove"])
def test_with_calendar_months_no_row_is_a_salary(seeded, call):
    _save(seeded)
    put_settings(seeded, by_calendar("2026-01"))
    with pytest.raises(salary.NotASalary):
        call(seeded)
