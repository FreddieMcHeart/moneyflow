from dataclasses import replace
from decimal import Decimal

import pytest

from moneyflow.core.model import PlanLine
from moneyflow.storage import store


def test_store_load_plan_lines_empty(store_conn):
    assert store.load_plan_lines(store_conn) == ()


def test_store_load_plan_lines_ordered_by_id_on_both_backends(store_conn):
    store.replace_imported(
        store_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"), fx_rates=(),
        plan_lines=(
            PlanLine("b", "2099-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
            PlanLine("a", "2099-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        ), category_colours={},
    )
    assert store.load_plan_lines(store_conn) == (
        PlanLine("a", "2099-01", "Food", "Cafe", "USD", Decimal("120.50"), "template", True),
        PlanLine("b", "2099-01", "Rent", "", "UAH", Decimal("100.00"), None, False),
    )


# ---------------------------------------------------------------- set_plan_amount (MF-19/T1, spec 5 and 6)


def _seed_plan(store_conn, *lines):
    store.replace_imported(
        store_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"), fx_rates=(), plan_lines=lines, category_colours={},
    )


def test_set_plan_amount_updates_the_line_keeping_its_id_and_handed_over_and_marks_it_app(store_conn):
    _seed_plan(store_conn, PlanLine("2099-01|Food|Cafe|UAH", "2099-01", "Food", "Cafe", "UAH", Decimal("100.00"), "template", True))
    stored = store.set_plan_amount(store_conn, "2099-01", "Food", "Cafe", "UAH", Decimal("250.50"))
    expected = PlanLine("2099-01|Food|Cafe|UAH", "2099-01", "Food", "Cafe", "UAH", Decimal("250.50"), "app", True)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_keeps_a_custom_id_on_update(store_conn):
    _seed_plan(store_conn, PlanLine("page-7", "2099-01", "Food", "Cafe", "UAH", Decimal("100.00"), None, False))
    stored = store.set_plan_amount(store_conn, "2099-01", "Food", "Cafe", "UAH", Decimal("0.00"))
    expected = PlanLine("page-7", "2099-01", "Food", "Cafe", "UAH", Decimal("0.00"), "app", False)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_inserts_a_missing_line_with_the_import_id_form_source_app_and_not_handed_over(store_conn):
    _seed_plan(store_conn)
    stored = store.set_plan_amount(store_conn, "2099-02", "Food", "Cafe", "USD", Decimal("12.00"))
    expected = PlanLine("2099-02|Food|Cafe|USD", "2099-02", "Food", "Cafe", "USD", Decimal("12.00"), "app", False)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_inserts_a_line_with_no_subcategory_as_an_empty_string(store_conn):
    _seed_plan(store_conn)
    stored = store.set_plan_amount(store_conn, "2099-02", "Rent", "", "UAH", Decimal("800.00"))
    expected = PlanLine("2099-02|Rent||UAH", "2099-02", "Rent", "", "UAH", Decimal("800.00"), "app", False)
    assert stored == expected
    assert store.load_plan_lines(store_conn) == (expected,)


def test_set_plan_amount_touches_only_the_line_of_its_own_key(store_conn):
    uah = PlanLine("a", "2099-01", "Food", "Cafe", "UAH", Decimal("100.00"), "template", True)
    usd = PlanLine("b", "2099-01", "Food", "Cafe", "USD", Decimal("5.00"), "template", True)
    other_month = PlanLine("c", "2099-02", "Food", "Cafe", "UAH", Decimal("100.00"), "template", True)
    _seed_plan(store_conn, uah, usd, other_month)
    store.set_plan_amount(store_conn, "2099-01", "Food", "Cafe", "UAH", Decimal("1.00"))
    assert store.load_plan_lines(store_conn) == (
        PlanLine("a", "2099-01", "Food", "Cafe", "UAH", Decimal("1.00"), "app", True), usd, other_month)


def test_replace_imported_without_plan_lines_leaves_an_app_saved_line_unchanged_GUARD(store_conn):
    """Guard test, not red: the stub writes nothing, so this passes on it. It pins spec 5 on both backends."""
    saved = PlanLine("2099-01|Food|Cafe|UAH", "2099-01", "Food", "Cafe", "UAH", Decimal("250.50"), "app", False)
    _seed_plan(store_conn, saved)
    store.replace_imported(
        store_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"), fx_rates=(), plan_lines=None, category_colours={},
    )
    assert store.load_plan_lines(store_conn) == (saved,)


# ---------------------------------------------------------------- due day (MF-42/T1, spec 5)


def _line(month, currency="UAH", *, category="Food", subcategory="Cafe", amount="100.00"):
    line_id = f"{month}|{category}|{subcategory}|{currency}"
    return PlanLine(line_id, month, category, subcategory, currency, Decimal(amount), "template", False)


def _seed_days(store_conn, *pairs):
    """Seed (line, day) pairs; the day is written into the stored document directly."""
    _seed_plan(store_conn, *(line for line, _ in pairs))
    for line, day in pairs:
        if day is not None:
            store_conn.db.plan_lines.update_one({"_id": line.id}, {"$set": {"due_day": day}})


def _stored_days(store_conn):
    return {d["_id"]: d.get("due_day") for d in store_conn.db.plan_lines.find()}


def _money_and_source(store_conn):
    return {d["_id"]: (str(d["amount"]), d["source"]) for d in store_conn.db.plan_lines.find()}


def test_load_plan_lines_returns_the_stored_day(store_conn):
    _seed_days(store_conn, (_line("2099-01"), 15))
    assert [line.due_day for line in store.load_plan_lines(store_conn)] == [15]


def test_replace_imported_stores_the_day_of_a_new_line(store_conn):
    _seed_plan(store_conn, replace(_line("2099-01"), due_day=15))
    assert _stored_days(store_conn) == {"2099-01|Food|Cafe|UAH": 15}


def test_replace_imported_writes_a_line_whose_day_alone_changed(store_conn):
    _seed_plan(store_conn, replace(_line("2099-01"), due_day=15))
    _seed_plan(store_conn, replace(_line("2099-01"), due_day=20))
    assert _stored_days(store_conn) == {"2099-01|Food|Cafe|UAH": 20}


def test_a_document_without_the_day_reads_as_no_day(store_conn):
    _seed_plan(store_conn, _line("2099-01"))
    store_conn.db.plan_lines.update_one({}, {"$unset": {"due_day": ""}})
    assert [line.due_day for line in store.load_plan_lines(store_conn)] == [None]


def test_set_due_day_for_one_month_leaves_the_other_months(store_conn):
    _seed_days(store_conn, (_line("2099-01"), 3), (_line("2099-02"), 3), (_line("2099-03"), 3))
    assert store.set_due_day(store_conn, "2099-02", "Food", "Cafe", 15, False) == 1
    assert _stored_days(store_conn) == {
        "2099-01|Food|Cafe|UAH": 3, "2099-02|Food|Cafe|UAH": 15, "2099-03|Food|Cafe|UAH": 3}


def test_set_due_day_forward_takes_the_month_and_later_only(store_conn):
    _seed_days(store_conn, (_line("2099-01"), 3), (_line("2099-02"), 3), (_line("2099-03"), None))
    assert store.set_due_day(store_conn, "2099-02", "Food", "Cafe", 15, True) == 2
    assert _stored_days(store_conn) == {
        "2099-01|Food|Cafe|UAH": 3, "2099-02|Food|Cafe|UAH": 15, "2099-03|Food|Cafe|UAH": 15}


def test_set_due_day_none_clears_the_day(store_conn):
    _seed_days(store_conn, (_line("2099-01"), 15))
    assert store.set_due_day(store_conn, "2099-01", "Food", "Cafe", None, False) == 1
    assert _stored_days(store_conn) == {"2099-01|Food|Cafe|UAH": None}


def test_set_due_day_counts_a_line_that_already_has_that_day(store_conn):
    _seed_days(store_conn, (_line("2099-01"), 15))
    assert store.set_due_day(store_conn, "2099-01", "Food", "Cafe", 15, False) == 1


def test_set_due_day_takes_both_currencies_of_the_key_and_no_other_key(store_conn):
    _seed_days(
        store_conn, (_line("2099-01"), None), (_line("2099-01", "USD"), None),
        (_line("2099-01", subcategory="Bar"), None), (_line("2099-01", category="Rent"), None),
    )
    assert store.set_due_day(store_conn, "2099-01", "Food", "Cafe", 15, False) == 2
    assert _stored_days(store_conn) == {
        "2099-01|Food|Cafe|UAH": 15, "2099-01|Food|Cafe|USD": 15,
        "2099-01|Food|Bar|UAH": None, "2099-01|Rent|Cafe|UAH": None}


def test_set_due_day_that_matches_nothing_returns_0_and_never_inserts(store_conn):
    _seed_days(store_conn, (_line("2099-01"), None))
    assert store.set_due_day(store_conn, "2099-01", "Food", "Cafe", 15, False) == 1  # positive control
    assert store.set_due_day(store_conn, "2099-02", "Food", "Cafe", 15, True) == 0
    assert store.set_due_day(store_conn, "2099-01", "Food", "Ghost", 15, False) == 0
    assert set(_stored_days(store_conn)) == {"2099-01|Food|Cafe|UAH"}


def test_set_due_day_leaves_amount_and_source(store_conn):
    _seed_days(store_conn, (_line("2099-01", amount="123.45"), None))
    before = _money_and_source(store_conn)
    assert store.set_due_day(store_conn, "2099-01", "Food", "Cafe", 15, False) == 1
    assert _money_and_source(store_conn) == before


# ---------------------------------------------------------------- payout date of an Income line (MF-51/T3)


def _income(month, currency="UAH"):
    return _line(month, currency, category="Income", subcategory="Job")


def _seed_payouts(store_conn, *triples):
    """Seed (line, day, flag); day and flag are written into the stored document directly, None leaves them out."""
    store.replace_imported(
        store_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Income"),
        fx_rates=(), plan_lines=tuple(line for line, _, _ in triples), category_colours={},
    )
    for line, day, flag in triples:
        fields = {k: v for k, v in (("due_day", day), ("due_prev_month", flag)) if v is not None}
        if fields:
            store_conn.db.plan_lines.update_one({"_id": line.id}, {"$set": fields})


def _stored_payouts(store_conn):
    return {f"{d['budget_month']} {d['currency']}": (d.get("due_day"), d.get("due_prev_month"))
            for d in store_conn.db.plan_lines.find()}


def test_the_payout_flag_round_trips(store_conn):
    _seed_payouts(store_conn, (replace(_income("2099-01"), due_day=30, due_prev_month=True), None, None))
    assert [(l.due_day, l.due_prev_month) for l in store.load_plan_lines(store_conn)] == [(30, True)]


def test_replace_imported_writes_a_line_whose_payout_flag_alone_changed(store_conn):
    _seed_payouts(store_conn, (replace(_income("2099-01"), due_day=30), None, None))
    _seed_payouts(store_conn, (replace(_income("2099-01"), due_day=30, due_prev_month=True), None, None))
    assert _stored_payouts(store_conn) == {"2099-01 UAH": (30, True)}


def test_a_document_without_the_payout_flag_reads_as_false(store_conn):
    _seed_payouts(store_conn, (_income("2099-01"), 30, None))
    store_conn.db.plan_lines.update_one({}, {"$unset": {"due_prev_month": ""}})
    assert [l.due_prev_month for l in store.load_plan_lines(store_conn)] == [False]


def test_a_payout_date_set_for_one_month_leaves_the_others(store_conn):
    _seed_payouts(store_conn, (_income("2099-01"), 3, False), (_income("2099-02"), 3, False), (_income("2099-03"), 3, False))
    assert store.set_due_day(store_conn, "2099-02", "Income", "Job", 30, False, prev_month=True) == 1
    assert _stored_payouts(store_conn) == {
        "2099-01 UAH": (3, False), "2099-02 UAH": (30, True), "2099-03 UAH": (3, False)}


def test_a_payout_date_set_forward_takes_the_month_and_later_only(store_conn):
    _seed_payouts(store_conn, (_income("2099-01"), 3, False), (_income("2099-02"), 3, False), (_income("2099-03"), None, None))
    assert store.set_due_day(store_conn, "2099-02", "Income", "Job", 30, True, prev_month=True) == 2
    assert _stored_payouts(store_conn) == {
        "2099-01 UAH": (3, False), "2099-02 UAH": (30, True), "2099-03 UAH": (30, True)}


def test_a_payout_date_is_set_on_both_currencies(store_conn):
    _seed_payouts(store_conn, (_income("2099-01"), None, None), (_income("2099-01", "USD"), None, None))
    assert store.set_due_day(store_conn, "2099-01", "Income", "Job", 30, False, prev_month=True) == 2
    assert _stored_payouts(store_conn) == {"2099-01 UAH": (30, True), "2099-01 USD": (30, True)}


def test_removing_a_payout_date_clears_day_and_flag(store_conn):
    _seed_payouts(store_conn, (_income("2099-01"), 30, True), (_income("2099-01", "USD"), 30, True))
    assert store.set_due_day(store_conn, "2099-01", "Income", "Job", None, False) == 2
    assert _stored_payouts(store_conn) == {"2099-01 UAH": (None, False), "2099-01 USD": (None, False)}


def test_no_day_with_the_flag_on_is_saved_as_none_and_false(store_conn):
    _seed_payouts(store_conn, (_income("2099-01"), 15, True))
    assert store.set_due_day(store_conn, "2099-01", "Income", "Job", None, False, prev_month=True) == 1
    assert _stored_payouts(store_conn) == {"2099-01 UAH": (None, False)}


@pytest.mark.parametrize("day", [15, None])
def test_the_payout_flag_on_a_spending_category_raises_and_writes_nothing(store_conn, day):
    _seed_payouts(store_conn, (_line("2099-01"), 3, None))
    with pytest.raises(ValueError):
        store.set_due_day(store_conn, "2099-01", "Food", "Cafe", day, False, prev_month=True)
    assert _stored_payouts(store_conn) == {"2099-01 UAH": (3, None)}


def test_a_due_day_of_a_spending_line_adds_no_payout_flag(store_conn):
    _seed_payouts(store_conn, (_line("2099-01"), None, None))
    store.set_due_day(store_conn, "2099-01", "Food", "Cafe", 15, False)
    assert "due_prev_month" not in store_conn.db.plan_lines.find_one()


def _new_income(store_conn):
    made = store.set_plan_amount(store_conn, "2099-05", "Income", "Job", "UAH", Decimal("1.00"))
    return (made.due_day, made.due_prev_month), _stored_payouts(store_conn)["2099-05 UAH"]


def test_a_new_income_line_takes_day_and_flag_of_the_nearest_earlier_line(store_conn):
    _seed_payouts(store_conn, (_income("2099-04", "UAH"), 20, False), (_income("2099-04", "USD"), 7, True))
    assert _new_income(store_conn) == ((7, True), (7, True))


def test_a_new_income_line_with_no_earlier_date_takes_day_and_flag_of_the_later_one(store_conn):
    _seed_payouts(store_conn, (_income("2099-07"), 30, True))
    assert _new_income(store_conn) == ((30, True), (30, True))


def test_a_new_income_line_does_not_mix_the_day_and_flag_of_two_neighbours(store_conn):
    _seed_payouts(store_conn, (_income("2099-03"), 30, True), (_income("2099-04"), 7, False))
    assert _new_income(store_conn) == ((7, False), (7, False))


def test_a_new_spending_line_has_no_payout_flag_in_its_document(store_conn):
    _seed_payouts(store_conn, (_line("2099-04"), 3, None))
    _insert(store_conn)
    assert "due_prev_month" not in store_conn.db.plan_lines.find_one({"budget_month": "2099-05"})


# ---------------------------------------------------------------- the day of a line set_plan_amount inserts


def _insert(store_conn, month="2099-05"):
    return store.set_plan_amount(store_conn, month, "Food", "Cafe", "UAH", Decimal("1.00"))


def _inserted_day(store_conn, month="2099-05"):
    returned = _insert(store_conn, month)
    return returned.due_day, _stored_days(store_conn)[f"{month}|Food|Cafe|UAH"]


def test_an_inserted_line_takes_the_day_of_the_nearest_earlier_line(store_conn):
    _seed_days(store_conn, (_line("2099-03"), 3), (_line("2099-04"), 10), (_line("2099-06"), 20))
    assert _inserted_day(store_conn) == (10, 10)


def test_an_inserted_line_skips_earlier_lines_without_a_day(store_conn):
    _seed_days(store_conn, (_line("2099-03"), 3), (_line("2099-04"), None))
    assert _inserted_day(store_conn) == (3, 3)


def test_an_inserted_line_with_no_earlier_day_takes_the_nearest_later_one(store_conn):
    _seed_days(store_conn, (_line("2099-04"), None), (_line("2099-06"), None), (_line("2099-07"), 20),
               (_line("2099-08"), 25))
    assert _inserted_day(store_conn) == (20, 20)


def test_an_inserted_line_takes_the_lowest_day_of_two_currencies_in_one_month(store_conn):
    _seed_days(store_conn, (_line("2099-04", "UAH"), 20), (_line("2099-04", "USD"), 7))
    assert _inserted_day(store_conn) == (7, 7)


def test_an_inserted_line_with_no_day_anywhere_on_its_key_has_none(store_conn):
    _seed_days(store_conn, (_line("2099-04"), None), (_line("2099-04", subcategory="Bar"), 3),
               (_line("2099-04", category="Rent"), 4))
    assert _inserted_day(store_conn) == (None, None)


def test_an_amount_edit_keeps_the_day(store_conn):
    _seed_days(store_conn, (_line("2099-05"), 15))
    assert _inserted_day(store_conn) == (15, 15)


def test_an_amount_edit_does_not_give_a_day_to_an_existing_line(store_conn):
    _seed_days(store_conn, (_line("2099-04"), 3), (_line("2099-05"), None))
    assert _inserted_day(store_conn) == (None, None)


# ---------------------------------------------------------------- the closed mark (MF-42/T4, spec 6a)


def _seed_marks(store_conn, *pairs):
    """Seed (line, mark) pairs; the mark is written into the stored document directly, None leaves it out."""
    _seed_plan(store_conn, *(line for line, _ in pairs))
    for line, mark in pairs:
        store_conn.db.plan_lines.update_one(
            {"_id": line.id}, {"$unset": {"closed": ""}} if mark is None else {"$set": {"closed": mark}})


def _stored_marks(store_conn):
    """True only for a document that stores true; a missing field is open."""
    return {d["_id"]: d.get("closed", False) for d in store_conn.db.plan_lines.find()}


def test_load_plan_lines_returns_the_stored_mark(store_conn):
    _seed_marks(store_conn, (_line("2099-01"), True))
    assert [line.closed for line in store.load_plan_lines(store_conn)] == [True]


def test_a_document_without_the_mark_reads_as_open(store_conn):
    _seed_marks(store_conn, (_line("2099-01"), None))
    assert [line.closed for line in store.load_plan_lines(store_conn)] == [False]


def test_replace_imported_stores_the_mark_of_a_new_line(store_conn):
    _seed_plan(store_conn, replace(_line("2099-01"), closed=True))
    assert _stored_marks(store_conn) == {"2099-01|Food|Cafe|UAH": True}


def test_replace_imported_writes_a_line_whose_mark_alone_changed(store_conn):
    _seed_plan(store_conn, _line("2099-01"))
    _seed_plan(store_conn, replace(_line("2099-01"), closed=True))
    assert _stored_marks(store_conn) == {"2099-01|Food|Cafe|UAH": True}


def test_set_line_closed_marks_one_month_only(store_conn):
    _seed_marks(store_conn, (_line("2099-01"), None), (_line("2099-02"), None), (_line("2099-03"), None))
    assert store.set_line_closed(store_conn, "2099-02", "Food", "Cafe", True) == 1
    assert _stored_marks(store_conn) == {
        "2099-01|Food|Cafe|UAH": False, "2099-02|Food|Cafe|UAH": True, "2099-03|Food|Cafe|UAH": False}


def test_set_line_closed_takes_both_currencies_of_the_key_and_no_other_key(store_conn):
    _seed_marks(
        store_conn, (_line("2099-01"), None), (_line("2099-01", "USD"), None),
        (_line("2099-01", subcategory="Bar"), None), (_line("2099-01", category="Rent"), None),
    )
    assert store.set_line_closed(store_conn, "2099-01", "Food", "Cafe", True) == 2
    assert _stored_marks(store_conn) == {
        "2099-01|Food|Cafe|UAH": True, "2099-01|Food|Cafe|USD": True,
        "2099-01|Food|Bar|UAH": False, "2099-01|Rent|Cafe|UAH": False}


def test_set_line_closed_false_undoes_the_mark(store_conn):
    _seed_marks(store_conn, (_line("2099-01"), True))
    assert store.set_line_closed(store_conn, "2099-01", "Food", "Cafe", False) == 1
    assert _stored_marks(store_conn) == {"2099-01|Food|Cafe|UAH": False}


def test_set_line_closed_that_matches_nothing_returns_0(store_conn):
    _seed_marks(store_conn, (_line("2099-01"), None))
    assert store.set_line_closed(store_conn, "2099-01", "Food", "Ghost", True) == 0


def test_set_line_closed_never_inserts(store_conn):
    _seed_marks(store_conn, (_line("2099-01"), None))
    assert store.set_line_closed(store_conn, "2099-02", "Food", "Cafe", True) == 0
    assert set(_stored_marks(store_conn)) == {"2099-01|Food|Cafe|UAH"}


def test_set_line_closed_leaves_amount_source_and_day(store_conn):
    _seed_days(store_conn, (_line("2099-01", amount="123.45"), 15))
    before = _money_and_source(store_conn), _stored_days(store_conn)
    assert store.set_line_closed(store_conn, "2099-01", "Food", "Cafe", True) == 1
    assert (_money_and_source(store_conn), _stored_days(store_conn)) == before


def test_an_amount_edit_keeps_the_mark(store_conn):
    _seed_marks(store_conn, (_line("2099-01"), True))
    store.set_plan_amount(store_conn, "2099-01", "Food", "Cafe", "UAH", Decimal("1.00"))
    assert _stored_marks(store_conn) == {"2099-01|Food|Cafe|UAH": True}


def test_an_inserted_line_is_open(store_conn):
    _seed_marks(store_conn, (_line("2099-04"), True))
    _insert(store_conn)
    assert _stored_marks(store_conn) == {"2099-04|Food|Cafe|UAH": True, "2099-05|Food|Cafe|UAH": False}


def test_an_inserted_line_is_open_when_the_other_line_of_the_key_is_closed(store_conn):
    _seed_marks(store_conn, (_line("2099-05", "USD"), True))
    _insert(store_conn)
    assert _stored_marks(store_conn) == {"2099-05|Food|Cafe|USD": True, "2099-05|Food|Cafe|UAH": False}
