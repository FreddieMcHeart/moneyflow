from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.model import FxRate, LedgerEntry, NO_SETTINGS, Ruling, Settings
from moneyflow.storage import store
from tests.core._builders import TODAY, account, owner, rule, ruling, tx
from tests.seed_ledger import seed_ledger
from tests.settings_helpers import put_settings
from tests.store_rows import insert_row, read_rows
from bson.decimal128 import Decimal128


def _entry(tid: str, category: str, amount: str = "-10.00") -> LedgerEntry:
    t = tx(tid)
    return LedgerEntry(tid, 0, t.date, "acc1", category, None, Decimal(amount), "UAH", "kept", None, "rule:r1", "expense", None, None, Decimal(amount), None, None)


def _write(store_conn, rules=(), rulings=(), transactions=(), categories=("food",), accounts=None, fx_rates=(), category_colours=None):
    return store.replace_imported(
        store_conn,
        owners=(owner(),),
        accounts=accounts or (account(),),
        transactions=transactions,
        rules=rules,
        rulings=rulings,
        categories=categories,
        fx_rates=fx_rates, category_colours={} if category_colours is None else category_colours,
    )


def _import_rule(id: str, **match):
    return replace(rule(id, 10, 0, "food", "cafe", **match), created_by="import")


def test_round_trip_inputs(store_conn):
    txs = (tx("t1", amount="10.50"), tx("t2", amount="0.01", direction="income"))
    rules = (_import_rule("r1", description_contains="shop", amount_lt="500"),)
    rulings = (replace(ruling("g1", "t1", "food", None), created_by="import"),)
    counts = _write(store_conn, rules, rulings, txs, ("food", "misc"))
    got = store.load_inputs(store_conn, today=TODAY)
    assert got.owners == (owner(),)
    assert got.accounts == (account(),)
    assert got.transactions == txs
    assert got.transactions[0].amount == Decimal("10.50")
    assert got.rules == rules
    assert got.rules[0].match == {"description_contains": "shop", "amount_lt": "500"}
    assert got.rules[0].result == {"category": "food", "subcategory": "cafe"}
    assert got.rulings == rulings
    assert got.categories == frozenset({"food", "misc"})
    assert {t: c.inserted for t, c in counts.items()} == {
        "owners": 1, "accounts": 1, "transactions": 2, "rules": 1, "rulings": 1, "categories": 2,
        "fx_rates": 0}


def test_inactive_rules_are_not_loaded(store_conn):
    _write(store_conn, rules=(replace(_import_rule("r1"), active=False), _import_rule("r2")))
    assert [r.id for r in store.load_inputs(store_conn, today=TODAY).rules] == ["r2"]


def test_save_ledger_replaces(store_conn):
    _write(store_conn, transactions=(tx("t1"), tx("t2"), tx("t3")), categories=("food", "misc"))
    seed_ledger(store_conn, (_entry("t1", "food"), _entry("t2", "misc")), summaries=())
    second = (_entry("t3", "misc", "-5.25"),)
    seed_ledger(store_conn, second, summaries=())
    assert store.load_ledger(store_conn) == second


def test_replace_imported_keeps_operator_rows(store_conn):
    txs = (tx("t1"),)
    _write(store_conn, transactions=txs)
    insert_row(store_conn, "rulings", {"id": "op1", "transaction_id": "t1", "kind": "category", "payload": {"category": "misc", "subcategory": None}, "created_by": "operator", "created_at": datetime(2026, 1, 1)})
    _write(store_conn, transactions=txs)
    assert [r.id for r in store.load_inputs(store_conn, today=TODAY).rulings] == ["op1"]


def test_replace_imported_keeps_operator_rules_and_categories(store_conn):
    _write(store_conn, rules=(_import_rule("r1"),), categories=("food",))
    (planted,) = read_rows(store_conn, "rules")
    insert_row(store_conn, "rules", {**planted, "id": "oprule", "created_by": "operator"})
    insert_row(store_conn, "categories", {"name": "opcat", "created_by": "operator"})
    _write(store_conn, rules=(_import_rule("r2"),), categories=("misc",))
    got = store.load_inputs(store_conn, today=TODAY)
    assert {r.id for r in got.rules} == {"oprule", "r2"}
    assert got.categories == frozenset({"opcat", "misc"})


def test_reimport_keeps_ruling_of_transaction_missing_from_source(store_conn):
    t1, t2 = tx("t1"), tx("t2")
    _write(store_conn, transactions=(t1, t2), rulings=(ruling("override:t1", "t1", "food"),))
    _write(store_conn, transactions=(t2,))
    rows = read_rows(store_conn, "rulings")
    assert [(r["id"], r["created_by"]) for r in rows] == [("override:t1", "import")]
    assert store.stale_transaction_ids(store_conn, ["t2"]) == ["t1"]


def test_reimport_replaces_ruling_of_transaction_still_in_source(store_conn):
    # negative control: passes before the fix, proved by mutation (see the task report)
    t1 = tx("t1")
    _write(store_conn, transactions=(t1,), rulings=(ruling("override:t1", "t1", "food"),))
    _write(store_conn, transactions=(t1,), rulings=(ruling("override:t1", "t1", "misc"),), categories=("food", "misc"))
    got = store.load_inputs(store_conn, today=TODAY).rulings
    assert len(got) == 1
    assert got[0].payload["category"] == "misc"


def _replace(store_conn, owners, accounts, rules=(), rulings=(), transactions=()):
    return store.replace_imported(
        store_conn, owners=owners, accounts=accounts, transactions=transactions,
        rules=rules, rulings=rulings, categories=("food",), fx_rates=(), category_colours={})


def test_owners_round_trip(store_conn):
    owners = (owner("a", budget=True, counterparty_strings=("ann", "a b")), owner("b", budget=False))
    _replace(store_conn, owners, (replace(account(), owner="a"),))
    got = store.load_inputs(store_conn, today=TODAY).owners
    assert got == owners
    assert isinstance(got[0].counterparty_strings, tuple)


def test_cash_from_round_trip(store_conn):
    cash = replace(account("cash1"), cash_from=date(2026, 11, 1), kind="cash")
    _replace(store_conn, (owner(),), (account(), cash))
    got = {a.id: a.cash_from for a in store.load_inputs(store_conn, today=TODAY).accounts}
    assert got == {"acc1": None, "cash1": date(2026, 11, 1)}


def test_exclude_rule_and_ruling_kinds_round_trip(store_conn):
    exclude_rule = replace(
        rule("x1", 10, 0, "food", description_contains="kb"), kind="exclude", created_by="import",
        result={"reason": "miles-to-charity", "paired": True},
    )
    exclude_ruling = Ruling("exclude:r:t1", "t1", "exclude", {"reason": "r", "note": None}, "import")
    white = Ruling("white_card:t1", "t1", "white_card", {}, "import")
    _replace(store_conn, (owner(),), (account(),), rules=(exclude_rule,), rulings=(exclude_ruling, white),
             transactions=(tx("t1"),))
    got = store.load_inputs(store_conn, today=TODAY)
    assert got.rules == (exclude_rule,)
    assert got.rules[0].result == {"reason": "miles-to-charity", "paired": True}
    assert got.rulings == (exclude_ruling, white)
    assert got.rulings[1].payload == {}


def test_reimport_with_ruling_id_held_by_operator_raises_import_collision(store_conn):
    t1 = tx("t1")
    _write(store_conn, transactions=(t1,))
    insert_row(store_conn, "rulings", {"id": "override:t1", "transaction_id": "t1", "kind": "category", "payload": {"category": "misc", "subcategory": None}, "created_by": "operator", "created_at": datetime(2026, 1, 1)})
    with pytest.raises(store.ImportCollision) as err:
        _write(store_conn, transactions=(t1,), rulings=(ruling("override:t1", "t1", "food"),))
    assert err.value.ruling_id == "override:t1"
    rows = read_rows(store_conn, "rulings")
    assert [(r["id"], r["created_by"]) for r in rows] == [("override:t1", "operator")]


def test_new_rule_and_ruling_kinds_accepted_by_db(store_conn):
    rules = tuple(
        replace(rule(f"r{i}", 10, i, "food", None, description_contains="x"), kind=k, created_by="import")
        for i, k in enumerate(("credit_repayment", "cancellation", "person_return", "investment_withdrawal"))
    )
    rulings = tuple(Ruling(f"{k}:t1", "t1", k, {}, "import") for k in ("split", "reimbursement", "debt"))
    _write(store_conn, rules=rules, rulings=rulings, transactions=(tx("t1"),))
    assert [r.kind for r in store.load_inputs(store_conn, today=TODAY).rules] == [r.kind for r in rules]


def test_transaction_source_round_trip(store_conn):
    txs = (tx("t1"), tx("m1", source="manual"))
    _write(store_conn, transactions=txs)
    assert {t.id: t.source for t in store.load_inputs(store_conn, today=TODAY).transactions} == {"t1": "bank", "m1": "manual"}


def test_reimport_replaces_manual_transaction(store_conn):
    first = tx("manual-1", amount="10.00", source="manual")
    second = replace(first, amount=Decimal("25.00"), description="edited")
    _write(store_conn, transactions=(first,), rulings=(ruling("manual:manual-1", "manual-1", "food"),))
    _write(store_conn, transactions=(second,), rulings=(ruling("manual:manual-1", "manual-1", "misc"),),
           categories=("food", "misc"))
    got = store.load_inputs(store_conn, today=TODAY)
    assert [(t.id, t.source, t.amount, t.description) for t in got.transactions] == [
        ("manual-1", "manual", Decimal("25.00"), "edited")
    ]
    assert [(g.id, g.payload["category"]) for g in got.rulings] == [("manual:manual-1", "misc")]


def test_fx_rates_round_trip(store_conn):
    rates = (
        FxRate("r1", date(2026, 1, 5), Decimal("41.2500"), "sell", "bank"),
        FxRate("r2", date(2026, 1, 5), Decimal("41.1000"), "official", "nbu"),
        FxRate("r3", date(2026, 1, 6), Decimal("41.3333"), "effective", "paired-transfer"),
        FxRate("r4", date(2026, 1, 7), Decimal("41.4000"), "midpoint", "bank-currency"),
    )
    _write(store_conn, fx_rates=rates)
    assert store.load_inputs(store_conn, today=TODAY).fx_rates == rates


def test_account_floor_step_and_cash_opening_round_trip(store_conn):
    accounts = (
        replace(account("fop", "USD"), fx_income_floor_step=Decimal("100")),
        replace(account("cash"), cash_from=date(2026, 11, 1), cash_opening=Decimal("1234.50"), kind="cash"),
        account("plain"),
    )
    _write(store_conn, accounts=accounts)
    got = {a.id: a for a in store.load_inputs(store_conn, today=TODAY).accounts}
    assert got["fop"].fx_income_floor_step == Decimal("100")
    assert got["cash"].cash_opening == Decimal("1234.50")
    assert got["plain"].fx_income_floor_step == Decimal("5")
    assert got["plain"].cash_opening is None


def test_attribute_ruling_kind_accepted_by_db(store_conn):
    attribute = Ruling("attribute:t1", "t1", "attribute", {"budget_month": "2026-01"}, "import")
    _write(store_conn, rulings=(attribute,), transactions=(tx("t1"),))
    assert store.load_inputs(store_conn, today=TODAY).rulings == (attribute,)


def test_outside_cycle_status_accepted_by_db(store_conn):
    _write(store_conn, transactions=(tx("t1"), tx("t2")), categories=("food", "misc"))
    entry = replace(_entry("t1", "food"), status="outside_cycle")
    seed_ledger(store_conn, (entry,), summaries=())
    assert store.load_ledger(store_conn) == (entry,)


def test_waiting_status_accepted_by_db(store_conn):
    _write(store_conn, transactions=(tx("t1"),), categories=("food",))
    entry = replace(_entry("t1", "food"), status="waiting")
    seed_ledger(store_conn, (entry,), summaries=())
    assert store.load_ledger(store_conn) == (entry,)
    assert store.count_unresolved(store_conn) == 0


def test_ledger_entry_fx_columns_round_trip(store_conn):
    _write(store_conn, transactions=(tx("t1"), tx("t2")), categories=("food", "misc"))
    entry = replace(
        _entry("t1", "food"), budget_month="2026-01", amount_uah=Decimal("-415.00"),
        rate=Decimal("41.5000"), rate_kind="sell",
    )
    bare = replace(_entry("t2", "food"), status="excluded", amount_uah=None)  # a counted row must be converted
    seed_ledger(store_conn, (entry, bare), summaries=())
    assert store.load_ledger(store_conn) == (entry, bare)
    assert (bare.budget_month, bare.amount_uah, bare.rate, bare.rate_kind) == (None, None, None, None)


def test_save_ledger_writes_cycle_and_fx_columns(store_conn):
    _write(store_conn, transactions=(tx("t1"), tx("t2")), categories=("food", "misc"))
    usd = replace(
        _entry("t1", "food"), currency="USD", budget_month="2026-01", amount_uah=Decimal("-415.00"),
        rate=Decimal("41.5000"), rate_kind="sell",
    )
    outside = replace(_entry("t2", "food"), status="outside_cycle", amount_uah=None)
    seed_ledger(store_conn, (usd, outside), summaries=())
    loaded = {e.transaction_id: e for e in store.load_ledger(store_conn)}
    assert (loaded["t1"].status, loaded["t1"].budget_month, loaded["t1"].amount_uah, loaded["t1"].rate,
            loaded["t1"].rate_kind) == ("kept", "2026-01", Decimal("-415.00"), Decimal("41.5000"), "sell")
    assert (loaded["t2"].status, loaded["t2"].budget_month, loaded["t2"].amount_uah, loaded["t2"].rate,
            loaded["t2"].rate_kind) == ("outside_cycle", None, None, None, None)


def test_load_inputs_carries_today(store_conn):
    _write(store_conn)
    assert store.load_inputs(store_conn, today=TODAY).today == TODAY


# ---------------------------------------------------------------- category colours (MF-15/T1)

_NAMES = ("Food", "Rent", "Transport")


def _colours(store_conn, colours):
    return _write(store_conn, categories=_NAMES, category_colours=colours)


def test_category_colours_round_trip_leaves_out_a_category_with_none(store_conn):
    _colours(store_conn, {"Food": "#e8a87c", "Rent": "#8fb8de"})
    assert store.load_category_colours(store_conn) == {"Food": "#e8a87c", "Rent": "#8fb8de"}


def test_a_different_yaml_colour_over_a_stored_one_is_unchanged_and_the_stored_colour_stays(store_conn):
    _colours(store_conn, {"Food": "#e8a87c"})
    unchanged = _colours(store_conn, {"Food": "#e8a87c"})
    assert unchanged["categories"].updated == 0
    differs = _colours(store_conn, {"Food": "#9ccc9c"})
    assert (differs["categories"].updated, differs["categories"].inserted) == (0, 0)
    assert store.load_category_colours(store_conn) == {"Food": "#e8a87c"}


def test_a_colour_removed_from_the_yaml_keeps_the_stored_colour(store_conn):
    _colours(store_conn, {"Food": "#e8a87c", "Rent": "#8fb8de"})
    assert store.load_category_colours(store_conn) == {"Food": "#e8a87c", "Rent": "#8fb8de"}
    removed = _colours(store_conn, {"Rent": "#8fb8de"})
    assert (removed["categories"].updated, removed["categories"].inserted) == (0, 0)
    assert store.load_category_colours(store_conn) == {"Food": "#e8a87c", "Rent": "#8fb8de"}


def test_a_saved_colour_survives_a_reimport_with_a_different_yaml_colour(store_conn):
    _colours(store_conn, {"Food": "#e8a87c"})
    store.set_category_colour(store_conn, "Food", "#112233")
    _colours(store_conn, {"Food": "#e8a87c", "Rent": "#8fb8de"})
    assert store.load_category_colours(store_conn) == {"Food": "#112233", "Rent": "#8fb8de"}


def test_a_null_stored_colour_takes_the_yaml_colour_on_reimport(store_conn):
    _colours(store_conn, {})
    assert store.load_category_colours(store_conn) == {}
    filled = _colours(store_conn, {"Food": "#e8a87c"})
    assert filled["categories"].updated == 1
    assert store.load_category_colours(store_conn) == {"Food": "#e8a87c"}


def test_a_new_category_takes_the_yaml_colour_while_a_stored_one_keeps_its_own(store_conn):
    _write(store_conn, categories=("Food",), category_colours={"Food": "#e8a87c"})
    _write(store_conn, categories=("Food", "Rent"), category_colours={"Food": "#9ccc9c", "Rent": "#8fb8de"})
    assert store.load_category_colours(store_conn) == {"Food": "#e8a87c", "Rent": "#8fb8de"}


def test_a_category_removed_from_the_yaml_is_deleted_with_its_colour_and_a_kept_one_keeps_its_own(store_conn):
    _write(store_conn, categories=("Food", "Rent"), category_colours={"Food": "#e8a87c", "Rent": "#8fb8de"})
    _write(store_conn, categories=("Rent",), category_colours={})
    assert store.load_category_colours(store_conn) == {"Rent": "#8fb8de"}


def test_set_category_colour_round_trips_through_load_category_colours(store_conn):
    _colours(store_conn, {"Food": "#e8a87c"})
    assert store.set_category_colour(store_conn, "Food", "#112233") is None
    store.set_category_colour(store_conn, "Rent", "#445566")
    assert store.load_category_colours(store_conn) == {"Food": "#112233", "Rent": "#445566"}


def test_set_category_colour_for_an_unknown_name_raises_key_error_and_writes_nothing(store_conn):
    _colours(store_conn, {"Food": "#e8a87c"})
    with pytest.raises(KeyError):
        store.set_category_colour(store_conn, "Ghost", "#112233")
    assert store.load_category_colours(store_conn) == {"Food": "#e8a87c"}


def test_a_colour_for_an_unknown_category_is_refused_before_any_write(store_conn):
    with pytest.raises(ValueError, match="Ghost"):
        _colours(store_conn, {"Food": "#e8a87c", "Ghost": "#8fb8de"})
    assert store.load_inputs(store_conn, today=TODAY).categories == frozenset()
    assert store.load_category_colours(store_conn) == {}


def test_counted_on_ruling_is_stored_and_read_back(store_conn):
    rulings = (
        Ruling("counted_on:t1", "t1", "counted_on", {"date": "2026-02-01", "part": None}, "import"),
        Ruling("counted_on:t2:1", "t2", "counted_on", {"date": "2026-02-01", "part": "1"}, "import"),
    )
    _write(store_conn, rulings=rulings, transactions=(tx("t1"), tx("t2")))
    assert sorted(store.load_inputs(store_conn, today=TODAY).rulings, key=lambda r: r.id) == list(rulings)


# ---------------------------------------------------------------- settings (MF-50/T3)

EUR_SETTINGS = Settings("EUR", "calendar", "2026-03", Decimal("0.01"))


def test_settings_are_stored_as_the_settings_document_of_build_state():
    assert store.settings_document(EUR_SETTINGS) == {
        "_id": "settings", "base_currency": "EUR", "months": "calendar", "first_month": "2026-03",
        "usd_floor_step": Decimal128("0.01"),
    }


def test_a_stored_settings_document_comes_back_equal(store_conn):
    put_settings(store_conn, EUR_SETTINGS)
    assert store.load_settings(store_conn) == EUR_SETTINGS


def test_a_database_without_the_settings_document_has_no_settings(store_conn):
    assert store.load_settings(store_conn) == NO_SETTINGS
    assert store.load_inputs(store_conn, today=TODAY).settings == NO_SETTINGS


def test_load_inputs_carries_the_settings(store_conn):
    put_settings(store_conn, EUR_SETTINGS)
    assert store.load_inputs(store_conn, today=TODAY).settings == EUR_SETTINGS
