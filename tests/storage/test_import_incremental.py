"""Task 2 (phase 0c): the import writes only what changed, counts per table, operator rows untouched."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

from moneyflow.core.model import FxRate, PlanLine
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import account, owner, rule, ruling, tx
from tests.store_rows import insert_row, read_rows

_KEYS = {
    "owners": "id", "accounts": "id", "transactions": "id", "rules": "id", "rulings": "id",
    "categories": "name", "fx_rates": "id", "plan_lines": "id",
}
_ZERO = (0, 0, 0)


def _plan(category: str, subcategory: str = "", amount: str = "100.00") -> PlanLine:
    return PlanLine(
        id=f"2026-01|{category}|{subcategory}|UAH", budget_month="2026-01", category=category,
        subcategory=subcategory, currency="UAH", amount=Decimal(amount), source="template", handed_over=False,
    )


def _import_rule(id: str, **match):
    return replace(rule(id, 10, 0, "food", "cafe", **match), created_by="import")


def _import_ruling(id: str, tid: str, category: str = "food"):
    return replace(ruling(id, tid, category), created_by="import")


def _input(**over):
    base = dict(
        owners=(owner(),),
        accounts=(account(),),
        transactions=(tx("t1", amount="10.00"), tx("t2", amount="20.00")),
        rules=(_import_rule("r1", description_contains="shop"),),
        rulings=(_import_ruling("g1", "t1"),),
        categories=("food", "misc"),
        fx_rates=(FxRate("x1", date(2026, 1, 5), Decimal("41.2500"), "sell", "bank"),),
        category_colours={},
        plan_lines=(_plan("food"), _plan("misc", "x")),
    )
    base.update(over)
    return base


def _write(store_conn, **over):
    return store.replace_imported(store_conn, **_input(**over))


def _snapshot(conn) -> dict:
    """Every stored document of the imported collections, minus the probe field."""
    return {
        (t, doc["_id"]): {k: v for k, v in doc.items() if k != "_probe"}
        for t in _KEYS
        for doc in conn.db[t].find()
    }


def _plant_probe(conn) -> None:
    """Put a marker on every document. A document that is deleted and re-inserted, or replaced, loses it, even when
    the new content is identical; a same-value $set does not touch it, because a no-op update writes nothing."""
    for t in _KEYS:
        conn.db[t].update_many({}, {"$set": {"_probe": 1}})


def _probed(conn, keys=None) -> set:
    """The (collection, _id) keys whose document still carries the probe."""
    return {(t, d["_id"]) for t in _KEYS for d in conn.db[t].find({"_probe": 1}) if keys is None or (t, d["_id"]) in keys}


def _iud(counts, table):
    return tuple(counts[table][:3])


def test_second_import_of_same_input_writes_nothing(mongo_conn):
    first = _write(mongo_conn)
    assert all(first[t][0] > 0 for t in ("owners", "accounts", "transactions", "rules", "rulings", "categories",
                                         "fx_rates", "plan_lines"))
    before = _snapshot(mongo_conn)
    _plant_probe(mongo_conn)
    second = _write(mongo_conn)
    assert set(second) == set(_KEYS)
    for table, got in second.items():
        assert tuple(got[:3]) == _ZERO, table
        assert got[3] == first[table][0], table
    assert _snapshot(mongo_conn) == before
    assert _probed(mongo_conn) == set(before)  # every document kept its probe: none was rewritten, even to equal values


def test_counts_are_inserted_updated_deleted_unchanged(store_conn):
    _write(store_conn)
    got = _write(store_conn, transactions=(tx("t1", amount="10.00"), tx("t2", amount="21.00")))
    assert got["transactions"] == (0, 1, 0, 1)


def test_one_changed_amount_is_the_only_write(store_conn):
    _write(store_conn)
    got = _write(store_conn, transactions=(tx("t1", amount="10.00"), tx("t2", amount="21.00")))
    assert _iud(got, "transactions") == (0, 1, 0)
    assert all(_iud(got, t) == _ZERO for t in _KEYS if t != "transactions")


def test_new_category_is_one_insert(store_conn):
    _write(store_conn)
    got = _write(store_conn, categories=("food", "misc", "travel"))
    assert _iud(got, "categories") == (1, 0, 0)
    assert all(_iud(got, t) == _ZERO for t in _KEYS if t != "categories")


def test_removed_import_rule_is_one_delete(store_conn):
    _write(store_conn)
    got = _write(store_conn, rules=())
    assert _iud(got, "rules") == (0, 0, 1)
    assert all(_iud(got, t) == _ZERO for t in _KEYS if t != "rules")


def test_changed_rule_ruling_and_fx_rate_are_updates_not_replacements(mongo_conn):
    _write(mongo_conn)
    before = _snapshot(mongo_conn)
    _plant_probe(mongo_conn)
    got = _write(
        mongo_conn,
        rules=(_import_rule("r1", description_contains="other"),),
        rulings=(_import_ruling("g1", "t1", "misc"),),
        fx_rates=(FxRate("x1", date(2026, 1, 5), Decimal("41.3000"), "sell", "bank"),),
    )
    for table in ("rules", "rulings", "fx_rates"):
        assert _iud(got, table) == (0, 1, 0), table
    after = _snapshot(mongo_conn)
    changed = {("rules", "r1"), ("rulings", "g1"), ("fx_rates", "x1")}
    assert {k for k in before if before[k] != after[k]} == changed
    assert _probed(mongo_conn) == set(before)  # changed rows were updated in place, the others not rewritten


def test_changed_owner_budget_flag_moves_without_touching_other_rows(store_conn):
    _write(store_conn, owners=(owner("a", budget=True), owner("b", budget=False)),
           accounts=(replace(account(), owner="a"),))
    got = _write(store_conn, owners=(owner("a", budget=False), owner("b", budget=True)),
                 accounts=(replace(account(), owner="a"),))
    assert _iud(got, "owners") == (0, 2, 0)
    assert got["owners"][3] == 0


def test_import_removed_fx_rate_is_deleted(store_conn):
    _write(store_conn)
    got = _write(store_conn, fx_rates=())
    assert _iud(got, "fx_rates") == (0, 0, 1)


def test_operator_rule_ruling_and_category_survive_an_import_that_drops_import_ones(mongo_conn):
    _write(mongo_conn)
    oprule = mongo_conn.db.rules.find_one({"_id": "r1"})
    mongo_conn.db.rules.insert_one({**oprule, "_id": "oprule", "id": "oprule", "created_by": "operator"})
    insert_row(mongo_conn, "rulings", {
        "id": "op1", "transaction_id": "t1", "kind": "category",
        "payload": {"category": "misc", "subcategory": None}, "created_by": "operator",
        "created_at": datetime(2026, 1, 1)})
    insert_row(mongo_conn, "categories", {"name": "opcat", "created_by": "operator"})
    _plant_probe(mongo_conn)
    before = _snapshot(mongo_conn)
    got = _write(mongo_conn, rules=(), rulings=(), categories=(), plan_lines=())
    assert _iud(got, "rules") == (0, 0, 1)
    assert _iud(got, "rulings") == (0, 0, 1)
    assert _iud(got, "categories") == (0, 0, 2)
    after = _snapshot(mongo_conn)
    for key in (("rules", "oprule"), ("rulings", "op1"), ("categories", "opcat")):
        assert after[key] == before[key]
    assert {("rules", "oprule"), ("rulings", "op1"), ("categories", "opcat")} <= _probed(mongo_conn)
    assert {k[1] for k in after if k[0] in ("rules", "rulings", "categories")} == {"oprule", "op1", "opcat"}


def test_agent_rows_are_never_compared_or_deleted(store_conn):
    _write(store_conn)
    insert_row(store_conn, "categories", {"name": "agentcat", "created_by": "agent"})
    got = _write(store_conn)
    assert _iud(got, "categories") == _ZERO
    assert [r["name"] for r in read_rows(store_conn, "categories") if r["name"] == "agentcat"] == ["agentcat"]


def test_stale_transaction_and_its_ruling_are_kept(store_conn):
    _write(store_conn)
    got = _write(store_conn, transactions=(tx("t2", amount="20.00"),), rulings=())
    assert _iud(got, "transactions") == _ZERO
    assert _iud(got, "rulings") == _ZERO  # g1 belongs to stale t1: kept, as before
    assert store.stale_transaction_ids(store_conn, ["t2"]) == ["t1"]


def test_second_plan_lines_import_is_zero_zero_zero_and_one_dropped_line_is_one_delete(store_conn):
    assert _iud(_write(store_conn), "plan_lines") == (2, 0, 0)
    assert _iud(_write(store_conn), "plan_lines") == _ZERO
    counts = _write(store_conn, plan_lines=(_plan("food"),))
    assert _iud(counts, "plan_lines") == (0, 0, 1)
    assert [r["id"] for r in read_rows(store_conn, "plan_lines")] == ["2026-01|food||UAH"]


def test_changed_plan_amount_is_one_update(store_conn):
    _write(store_conn)
    counts = _write(store_conn, plan_lines=(_plan("food", amount="150.00"), _plan("misc", "x")))
    assert _iud(counts, "plan_lines") == (0, 1, 0)


def test_plan_lines_none_leaves_the_table_alone_and_returns_no_entry(store_conn):
    _write(store_conn)
    counts = _write(store_conn, plan_lines=None)
    assert "plan_lines" not in counts
    assert len(read_rows(store_conn, "plan_lines")) == 2


def test_second_identical_import_reports_zero_changes(store_conn):
    _write(store_conn)
    second = _write(store_conn)
    assert set(second) == set(_KEYS)
    assert all(tuple(c[:3]) == _ZERO for c in second.values())


# ---------------------------------------------------------------- MF-36/T2: transfers survive an import (AC5)


def test_an_import_run_leaves_transfers_and_debt_accounts_in_place(store_conn):
    from tests.services import test_transfers as svc
    from moneyflow.services import transfers
    from moneyflow.services.rebuild import rebuild
    from tests.core._builders import TODAY, attribute_ruling

    svc.seed(store_conn)
    first = svc.record(store_conn, "alice", "cash", "200.00", note="back")
    second = svc.record(store_conn, "cash", "bob", "30.00", day=21)
    before = (svc.stored(store_conn), svc.numbers(store_conn), svc.numbers(store_conn, "bob"))
    accounts = tuple(a for a in store.load_inputs(store_conn, today=TODAY).accounts if a.kind in ("bank", "cash"))
    counts = store.replace_imported(
        store_conn, owners=(owner(),), accounts=accounts, transactions=(tx("salary", account_id="inc", direction="income", amount="500.00", day=5, hour=9),),
        rules=(), rulings=(replace(attribute_ruling("salary", "2026-01"), created_by="import"),),
        categories=("Debts", "Food"), fx_rates=(), category_colours={})
    rebuild(store_conn, today=TODAY)
    assert "transfers" not in counts
    assert {t.id for t in svc.stored(store_conn)} == {first.id, second.id}
    assert (svc.stored(store_conn), svc.numbers(store_conn), svc.numbers(store_conn, "bob")) == before
    assert {a.id for a in store.load_inputs(store_conn, today=TODAY).accounts if a.kind == "debt"} == {"alice", "bob"}
    transfers.undo(store_conn, first.id, today=TODAY)
    assert [t.id for t in svc.stored(store_conn)] == [second.id]


# MF-40/T1: an import given the stored accounts leaves an investment account as it is


def test_t1_replace_imported_with_the_stored_accounts_leaves_the_investment_account_unchanged(store_conn):
    _write(store_conn)
    insert_row(store_conn, "accounts", {
        "id": "fund", "name": "Fund", "currency": "UAH", "owner": "o", "role": "investment", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal("1.00"), "cash_opening": None, "kind": "investment",
        "opening_balance": Decimal("5.00"), "note": "kept",
    })
    planted = store_conn.db.accounts.find_one({"_id": "fund"})
    stored = tuple(a for a in store.stored_accounts(store_conn) if a.kind == "investment")
    refused = None
    try:
        counts = _write(store_conn, accounts=(account(), *stored))
    except StoreRefused as refusal:
        refused = refusal.constraint
    assert refused is None
    assert _iud(counts, "accounts") == _ZERO
    assert store_conn.db.accounts.find_one({"_id": "fund"}) == planted
