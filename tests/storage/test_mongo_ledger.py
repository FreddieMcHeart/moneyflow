"""The ledger write and read on both backends: same rows in, same rows out."""

from dataclasses import asdict, replace
from datetime import date, datetime
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128
from pymongo.collection import Collection

from moneyflow.core.model import LedgerEntry, PlanLine
from moneyflow.core.names import InUse, NameChange, NamedInCode, NameTaken, NoSuchName
from moneyflow.core.reports import MonthSummary
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import INPUT_COLLECTIONS, StoreRefused
from tests.conftest import wait_for_indexes
from tests.core._builders import account, owner, rule, ruling, tx
from tests.seed_ledger import seed_ledger
from tests.store_rows import insert_row

TODAY = date(2026, 1, 31)
REFUSED = StoreRefused


def entry(tid: str, part: int = 0, amount: str = "-10.00", **fields) -> LedgerEntry:
    base = LedgerEntry(
        tid, part, date(2026, 1, 1), "acc1", "food", None, Decimal(amount), "UAH", "kept", None, "rule:r1",
        "expense", None, "2026-01", Decimal(amount), None, None,
    )
    return replace(base, **fields)


def summary(month: str = "2026-01") -> MonthSummary:
    return MonthSummary(
        month, date(2026, 1, 1), date(2026, 1, 31), False, 31, 0,
        {"UAH": Decimal("100.00"), "USD": Decimal("5.00")}, {"UAH": Decimal("-10.00")}, Decimal("90.00"),
    )


def seed(connection, transaction_ids, categories=("food",)) -> None:
    """The rows the ledger refers to: one account, the given transactions and categories."""
    connection.db.accounts.insert_one(mongo._to_document("accounts", asdict(account())))
    connection.db.transactions.insert_many([mongo._to_document("transactions", asdict(tx(t))) for t in transaction_ids])
    connection.db.categories.insert_many([{"_id": c, "name": c} for c in categories])


def save(connection, ledger, summaries=()) -> None:
    seed_ledger(connection, ledger, summaries=summaries)


def test_round_trip(store_conn):
    seed(store_conn, ["t1", "t2", "t3"])
    ledger = (entry("t1"), entry("t2", 0, "-5.50", subcategory="cafe"), entry("t2", 1, "-4.50"), entry("t3", 0, "7.00", direction="income"))
    save(store_conn, ledger, (summary(),))
    assert store.load_ledger(store_conn) == ledger


def test_nullable_fields_round_trip(store_conn):
    seed(store_conn, ["t1"])
    bare = entry("t1", category=None, budget_month=None, rate=None, rate_kind=None)
    save(store_conn, (bare,))
    assert store.load_ledger(store_conn) == (bare,)


def test_second_save_replaces_the_first(store_conn):
    seed(store_conn, ["t1", "t2"])
    save(store_conn, (entry("t1"), entry("t2")), (summary("2026-01"),))
    second = (entry("t2", amount="-3.00"),)
    save(store_conn, second, (summary("2026-02"),))
    assert store.load_ledger(store_conn) == second


def test_refused_save_keeps_the_previous_ledger(store_conn):
    seed(store_conn, ["t1"])
    first = (entry("t1"),)
    save(store_conn, first, (summary(),))
    with pytest.raises(REFUSED):
        save(store_conn, (entry("t1", amount="-1.00"), entry("t1", 1, account_id="nobody")))
    assert store.load_ledger(store_conn) == first


def test_save_ledger_2000_entries(store_conn):
    ids = [f"t{i:04d}" for i in range(2000)]
    seed(store_conn, ids)
    ledger = tuple(entry(t, amount=f"-{i % 97}.{i % 100:02d}") for i, t in enumerate(ids))
    save(store_conn, ledger, (summary(),))
    assert store.load_ledger(store_conn) == ledger


def test_failure_after_the_entries_were_replaced_keeps_both_collections(mongo_conn, monkeypatch):
    seed(mongo_conn, ["t1", "t2"])
    first = (entry("t1"),)
    save(mongo_conn, first, (summary("2026-01"),))
    summaries_before = list(mongo_conn.db.month_summaries.find().sort("_id"))
    real = Collection.insert_many

    def failing(self, docs, *args, **kwargs):
        if self.name == "month_summaries":
            raise RuntimeError("write failed after ledger_entries was replaced")
        return real(self, docs, *args, **kwargs)

    monkeypatch.setattr(Collection, "insert_many", failing)
    with pytest.raises(RuntimeError):
        save(mongo_conn, (entry("t2", amount="-3.00"),), (summary("2026-02"),))
    monkeypatch.undo()
    assert store.load_ledger(mongo_conn) == first
    assert list(mongo_conn.db.month_summaries.find().sort("_id")) == summaries_before


def test_mixed_case_ids_load_as_the_same_rows_on_both_backends(store_conn):
    ids = ["B1", "a1", "a_2", "A2"]
    seed(store_conn, ids)
    ledger = tuple(entry(t) for t in ids)
    save(store_conn, ledger)
    key = lambda e: (e.transaction_id, e.part)  # noqa: E731
    assert sorted(store.load_ledger(store_conn), key=key) == sorted(ledger, key=key)


def _created(collection: str) -> set[str]:
    """The names `migrate` gives the indexes of one collection."""
    names = {name for c, _, name, _ in mongo._INDEXES if c == collection}
    return names | ({f"{collection}_seq"} if collection in ("name_changes", "ruling_changes") else set())


def _indexes(connection) -> dict[str, list[str]]:
    return {c: sorted(wait_for_indexes(connection.db[c], _created(c))) for c in mongo.COLLECTIONS}


def test_migrate_twice_changes_nothing(mongo_db_url, mongo_conn):
    expected = {
        "plan_lines": {"plan_lines_key", "plan_lines_category_idx"}, "accounts": {"accounts_owner_idx"},
        "transactions": {"transactions_account_id_idx", "transactions_date_idx", "transactions_source_date_idx"},
        "rulings": {"rulings_transaction_id_idx"}, "fx_rates": {"fx_rates_kind_idx"},
        "ledger_entries": {"ledger_entries_account_id_idx", "ledger_entries_category_idx"},
    }
    mongo.migrate(mongo_db_url)
    first = _indexes(mongo_conn)
    mongo.migrate(mongo_db_url)
    assert _indexes(mongo_conn) == first
    for collection, names in expected.items():
        assert names <= set(first[collection]), collection


def _floats(value) -> list:
    if isinstance(value, float):
        return [value]
    if isinstance(value, dict):
        return [f for v in value.values() for f in _floats(v)]
    if isinstance(value, list):
        return [f for v in value for f in _floats(v)]
    return []


def test_no_float_in_any_stored_document(mongo_conn):
    seed(mongo_conn, ["t1"])
    save(mongo_conn, (entry("t1", rate=Decimal("39.1234"), rate_kind="sell", amount_uah=Decimal("-391.23")),), (summary(),))
    docs = [d for c in mongo.COLLECTIONS for d in mongo_conn.db[c].find()]
    assert len(docs) >= 5
    assert not [f for d in docs for f in _floats(d)]
    stored = mongo_conn.db.ledger_entries.find_one()
    assert isinstance(stored["amount"], Decimal128) and isinstance(stored["rate"], Decimal128)


def test_mongo_stores_the_colour_on_the_category_document_and_null_when_it_has_none(mongo_conn):
    store.replace_imported(
        mongo_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"), fx_rates=(), category_colours={"Food": "#e8a87c"},
    )
    assert mongo_conn.db.categories.find_one({"_id": "Food"}).get("colour", "missing") == "#e8a87c"
    assert mongo_conn.db.categories.find_one({"_id": "Rent"}).get("colour", "missing") is None
    assert mongo.load_category_colours(mongo_conn) == {"Food": "#e8a87c"}



def test_mongo_set_category_colour_leaves_the_import_record_as_it_was(mongo_conn):
    store.replace_imported(
        mongo_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food",), fx_rates=(), category_colours={"Food": "#e8a87c"},
    )
    before = mongo_conn.db.categories.find_one({"_id": "Food"})
    mongo.set_category_colour(mongo_conn, "Food", "#112233")
    after = mongo_conn.db.categories.find_one({"_id": "Food"})
    assert after["colour"] == "#112233"
    assert {k: v for k, v in after.items() if k != "colour"} == {k: v for k, v in before.items() if k != "colour"}


def test_mongo_set_category_colour_for_an_unknown_name_raises_key_error(mongo_conn):
    with pytest.raises(KeyError):
        mongo.set_category_colour(mongo_conn, "Ghost", "#112233")
    assert mongo_conn.db.categories.count_documents({}) == 0


def test_mongo_reimport_keeps_a_saved_colour_and_fills_a_null_one(mongo_conn):
    def run(colours):
        store.replace_imported(
            mongo_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Food", "Rent"), fx_rates=(), category_colours=colours,
        )

    run({"Food": "#e8a87c"})
    mongo.set_category_colour(mongo_conn, "Food", "#112233")
    run({"Food": "#9ccc9c", "Rent": "#8fb8de"})
    assert mongo.load_category_colours(mongo_conn) == {"Food": "#112233", "Rent": "#8fb8de"}
    assert mongo_conn.db.categories.find_one({"_id": "Food"})["colour"] == "#112233"


# MF-18: the store owns category names. Every test here runs on MongoDB only (spec section 6, Fork 4).

NAME_COLLECTIONS = (*mongo.COLLECTIONS, "subcategories", "name_changes")
_LONG_AGO = datetime(2026, 1, 1)


@pytest.fixture
def names_conn(mongo_conn):
    """A MongoDB store with every collection empty, the two MF-18 ones included."""
    for name in ("subcategories", "name_changes"):
        mongo_conn.db[name].delete_many({})
    yield mongo_conn
    for name in ("subcategories", "name_changes"):
        mongo_conn.db[name].delete_many({})


def _imported(factory, *args, **kw):
    return replace(factory(*args, **kw), created_by="import")


def seed_names(connection) -> None:
    """Groceries (colour, 1 ledger row, 1 plan line, 1 rule, 1 ruling, pair Cafe), Fun (1 ledger row, 1 plan line), Alpha (unused), Credit, Debts."""
    store.replace_imported(
        connection, owners=(owner(),), accounts=(account(),), transactions=(tx("t1"), tx("t2")),
        rules=(_imported(rule, "r1", 1, 0, "Groceries", "Cafe", description_contains="shop"),),
        rulings=(_imported(ruling, "g1", "t1", "Groceries", "Cafe"),),
        categories=("Groceries", "Fun", "Alpha", "Credit", "Debts"), fx_rates=(),
        category_colours={"Groceries": "#e8a87c"},
        plan_lines=[
            PlanLine("2026-01|Groceries|Cafe|UAH", "2026-01", "Groceries", "Cafe", "UAH", Decimal("10.00"), None, False),
            PlanLine("2026-01|Fun||UAH", "2026-01", "Fun", "", "UAH", Decimal("5.00"), None, False),
        ],
    )
    save(connection, (entry("t1", category="Groceries", subcategory="Cafe"), entry("t2", category="Fun", subcategory=None)))


def declare(connection, category: str, name: str) -> None:
    """A declared subcategory planted around the store API."""
    connection.db.subcategories.insert_one({"_id": f"{category}|{name}", "category": category, "name": name, "created_at": _LONG_AGO})


def snapshot(connection) -> dict[str, list[dict]]:
    return {c: sorted(connection.db[c].find(), key=lambda d: str(d["_id"])) for c in NAME_COLLECTIONS}


def ledger_names(connection) -> list[tuple[str, str | None, str | None]]:
    return sorted((e.transaction_id, e.category, e.subcategory) for e in store.load_ledger(connection))


def test_the_two_new_collections_are_store_collections_and_not_build_inputs():
    assert {"subcategories", "name_changes"} <= set(mongo.COLLECTIONS)
    assert not {"subcategories", "name_changes"} & set(INPUT_COLLECTIONS)


def _unique_indexes(connection, collection: str) -> list[list[str]]:
    return [
        [k for k, _ in spec["key"]]
        for spec in wait_for_indexes(connection.db[collection], _created(collection)).values() if spec.get("unique")
    ]


def test_migrate_creates_the_unique_indexes_of_the_two_collections(mongo_db_url, mongo_conn):
    mongo.migrate(mongo_db_url)
    assert ["category", "name"] in _unique_indexes(mongo_conn, "subcategories")
    assert ["seq"] in _unique_indexes(mongo_conn, "name_changes")


# add_category

def test_add_category_writes_an_operator_category(names_conn):
    mongo.add_category(names_conn, "Beta")
    doc = names_conn.db.categories.find_one({"_id": "Beta"})
    assert doc is not None
    assert (doc["name"], doc["created_by"]) == ("Beta", "operator")


@pytest.mark.parametrize("existing", ["Groceries", "Credit"])
def test_add_category_refuses_a_name_that_exists(names_conn, existing):
    seed_names(names_conn)
    before = snapshot(names_conn)
    with pytest.raises(NameTaken):
        mongo.add_category(names_conn, existing)
    assert snapshot(names_conn) == before


def test_add_category_appends_nothing_to_name_changes(names_conn):
    mongo.add_category(names_conn, "Beta")
    assert names_conn.db.categories.find_one({"_id": "Beta"}) is not None
    assert mongo.load_name_changes(names_conn) == ()
    assert names_conn.db.name_changes.count_documents({}) == 0


# remove_category

def test_remove_category_deletes_an_unused_category_and_appends_a_remove_mark(names_conn):
    seed_names(names_conn)
    mongo.remove_category(names_conn, "Alpha")
    assert names_conn.db.categories.find_one({"_id": "Alpha"}) is None
    assert names_conn.db.categories.count_documents({}) == 4
    assert mongo.load_name_changes(names_conn) == (NameChange(1, "Alpha", None, None, None),)
    doc = names_conn.db.name_changes.find_one({"_id": 1})
    assert doc is not None
    assert (doc["category"], doc["subcategory"], doc["new_category"], doc["new_subcategory"]) == ("Alpha", None, None, None)
    assert isinstance(doc["created_at"], datetime) and doc["created_at"].tzinfo is None


def test_remove_category_of_an_unknown_name_is_no_such_category(names_conn):
    seed_names(names_conn)
    with pytest.raises(NoSuchName) as refusal:
        mongo.remove_category(names_conn, "Ghost")
    assert refusal.value.kind == "category"


@pytest.mark.parametrize("name", ["Credit", "Debts"])
def test_remove_category_refuses_a_category_named_in_code(names_conn, name):
    seed_names(names_conn)
    before = snapshot(names_conn)
    with pytest.raises(NamedInCode):
        mongo.remove_category(names_conn, name)
    assert snapshot(names_conn) == before


def test_remove_category_refuses_a_used_one_and_names_every_use(names_conn):
    seed_names(names_conn)
    before = snapshot(names_conn)
    with pytest.raises(InUse) as refusal:
        mongo.remove_category(names_conn, "Groceries")
    assert refusal.value.detail == "used by: 1 ledger rows, 1 plan lines, 1 rules, 1 rulings"
    assert snapshot(names_conn) == before


def test_remove_category_counts_ledger_rows_of_every_status(names_conn):
    seed_names(names_conn)
    save(names_conn, (entry("t1", category="Groceries", subcategory="Cafe"), entry("t2", category="Alpha", status="excluded", reason="r")))
    with pytest.raises(InUse) as refusal:
        mongo.remove_category(names_conn, "Alpha")
    assert refusal.value.detail == "used by: 1 ledger rows"


def test_remove_category_counts_its_declared_subcategories(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Alpha", "Spare")
    declare(names_conn, "Alpha", "Other")
    with pytest.raises(InUse) as refusal:
        mongo.remove_category(names_conn, "Alpha")
    assert refusal.value.detail == "used by: 2 subcategories"


def test_a_category_only_a_rule_names_is_in_use(names_conn):
    seed_names(names_conn)
    store.replace_imported(
        names_conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1"), tx("t2")),
        rules=(_imported(rule, "r1", 1, 0, "Groceries", "Cafe", description_contains="shop"), _imported(rule, "r2", 1, 1, "Alpha", description_contains="x")),
        rulings=(_imported(ruling, "g1", "t1", "Groceries", "Cafe"),),
        categories=("Groceries", "Fun", "Alpha", "Credit", "Debts"), fx_rates=(), category_colours={},
    )
    with pytest.raises(InUse) as refusal:
        mongo.remove_category(names_conn, "Alpha")
    assert refusal.value.detail == "used by: 1 rules"


# R7: a removed name does not come back until it is added again

def test_add_category_deletes_the_remove_marks_of_that_name(names_conn):
    seed_names(names_conn)
    mongo.remove_category(names_conn, "Alpha")
    assert mongo.load_name_changes(names_conn) != ()
    mongo.add_category(names_conn, "Alpha")
    assert mongo.load_name_changes(names_conn) == ()
    assert names_conn.db.categories.find_one({"_id": "Alpha"})["created_by"] == "operator"


def test_add_category_keeps_the_marks_of_other_names_and_the_renames(names_conn):
    seed_names(names_conn)
    mongo.remove_category(names_conn, "Alpha")
    mongo.rename_category(names_conn, "Fun", "Leisure")
    mongo.add_category(names_conn, "Alpha")
    assert mongo.load_name_changes(names_conn) == (NameChange(2, "Fun", None, "Leisure", None),)


# R8: an app category that arrives in categories.yaml is adopted

def test_an_import_adopts_an_operator_category_it_now_carries(names_conn):
    names_conn.db.categories.insert_one({"_id": "Beta", "name": "Beta", "colour": None, "created_by": "operator"})
    try:
        store.replace_imported(
            names_conn, owners=(), accounts=(), transactions=(), rules=(), rulings=(), categories=("Beta",),
            fx_rates=(), category_colours={},
        )
    except Exception as error:  # noqa: BLE001
        pytest.fail(f"the import of an app category raised {type(error).__name__}")
    docs = list(names_conn.db.categories.find({"name": "Beta"}))
    assert [d["created_by"] for d in docs] == ["import"]


# rename_category

def test_rename_category_moves_the_categories_document_with_its_colour_and_origin(names_conn):
    seed_names(names_conn)
    mongo.rename_category(names_conn, "Groceries", "Food")
    assert names_conn.db.categories.find_one({"_id": "Groceries"}) is None
    doc = names_conn.db.categories.find_one({"_id": "Food"})
    assert doc is not None
    assert (doc["name"], doc["colour"], doc["created_by"]) == ("Food", "#e8a87c", "import")
    assert names_conn.db.categories.count_documents({}) == 5


def test_rename_category_rewrites_ledger_rows_in_place(names_conn):
    seed_names(names_conn)
    mongo.rename_category(names_conn, "Groceries", "Food")
    assert ledger_names(names_conn) == [("t1", "Food", "Cafe"), ("t2", "Fun", None)]
    assert names_conn.db.ledger_entries.count_documents({}) == 2


def test_rename_category_rewrites_plan_lines_and_their_ids(names_conn):
    seed_names(names_conn)
    mongo.rename_category(names_conn, "Groceries", "Food")
    assert sorted((p.id, p.category, p.subcategory) for p in mongo.load_plan_lines(names_conn)) == [
        ("2026-01|Food|Cafe|UAH", "Food", "Cafe"), ("2026-01|Fun||UAH", "Fun", ""),
    ]
    assert names_conn.db.plan_lines.count_documents({}) == 2


def test_rename_category_rewrites_rules_and_rulings(names_conn):
    seed_names(names_conn)
    mongo.rename_category(names_conn, "Groceries", "Food")
    inputs = store.load_inputs(names_conn, today=TODAY)
    assert [(r.id, r.result["category"], r.result["subcategory"]) for r in inputs.rules] == [("r1", "Food", "Cafe")]
    assert [(g.id, g.payload["category"], g.payload["subcategory"]) for g in inputs.rulings] == [("g1", "Food", "Cafe")]
    assert "Food" in inputs.categories and "Groceries" not in inputs.categories


def test_rename_category_moves_its_declared_subcategories(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Fun", "Spare")
    declare(names_conn, "Alpha", "Other")
    mongo.rename_category(names_conn, "Fun", "Leisure")
    docs = sorted((d["_id"], d["category"], d["name"]) for d in names_conn.db.subcategories.find())
    assert docs == [("Alpha|Other", "Alpha", "Other"), ("Leisure|Spare", "Leisure", "Spare")]


def test_rename_category_appends_one_name_change_per_call_with_rising_seq(names_conn):
    seed_names(names_conn)
    mongo.rename_category(names_conn, "Groceries", "Food")
    mongo.rename_category(names_conn, "Food", "Meals")
    assert mongo.load_name_changes(names_conn) == (
        NameChange(1, "Groceries", None, "Food", None), NameChange(2, "Food", None, "Meals", None),
    )
    assert [d["_id"] for d in names_conn.db.name_changes.find().sort("_id")] == [1, 2]


def test_rename_category_leaves_other_categories_alone(names_conn):
    seed_names(names_conn)
    mongo.rename_category(names_conn, "Groceries", "Food")
    assert names_conn.db.categories.find_one({"_id": "Food"}) is not None
    assert ledger_names(names_conn)[1] == ("t2", "Fun", None)
    assert names_conn.db.categories.find_one({"_id": "Fun"}) is not None
    assert names_conn.db.categories.find_one({"_id": "Alpha"}) is not None


@pytest.mark.parametrize("new", ["Fun", "Groceries"])
def test_rename_category_to_an_existing_name_or_the_same_name_is_refused(names_conn, new):
    seed_names(names_conn)
    before = snapshot(names_conn)
    with pytest.raises(NameTaken):
        mongo.rename_category(names_conn, "Groceries", new)
    assert snapshot(names_conn) == before


def test_rename_category_of_an_unknown_name_is_no_such_category_before_the_taken_check(names_conn):
    seed_names(names_conn)
    with pytest.raises(NoSuchName) as refusal:
        mongo.rename_category(names_conn, "Ghost", "Fun")
    assert refusal.value.kind == "category"


@pytest.mark.parametrize("fixed", ["Credit", "Debts"])
def test_rename_category_refuses_a_category_named_in_code_before_the_taken_check(names_conn, fixed):
    seed_names(names_conn)
    before = snapshot(names_conn)
    with pytest.raises(NamedInCode):
        mongo.rename_category(names_conn, fixed, "Groceries")
    assert snapshot(names_conn) == before


@pytest.mark.parametrize("edit", ["remove", "rename"])
def test_investments_is_named_in_code(names_conn, edit):
    seed_names(names_conn)
    names_conn.db.categories.insert_one({"_id": "Investments", "name": "Investments", "created_by": "import"})
    before = snapshot(names_conn)
    with pytest.raises(NamedInCode):
        if edit == "remove":
            mongo.remove_category(names_conn, "Investments")
        else:
            mongo.rename_category(names_conn, "Investments", "Savings")
    assert snapshot(names_conn) == before


# subcategories: add, load

def test_add_subcategory_writes_a_declared_subcategory_and_load_returns_it(names_conn):
    seed_names(names_conn)
    mongo.add_subcategory(names_conn, "Fun", "Spare")
    doc = names_conn.db.subcategories.find_one({"_id": "Fun|Spare"})
    assert doc is not None
    assert (doc["category"], doc["name"]) == ("Fun", "Spare")
    assert isinstance(doc["created_at"], datetime) and doc["created_at"].tzinfo is None
    ((category, name, created_at),) = mongo.load_subcategories(names_conn)
    assert (category, name, created_at) == ("Fun", "Spare", doc["created_at"])


def test_load_subcategories_is_sorted_by_category_then_name(names_conn):
    declare(names_conn, "Fun", "Zed")
    declare(names_conn, "Alpha", "Mid")
    declare(names_conn, "Fun", "Abe")
    assert [(c, n) for c, n, _ in mongo.load_subcategories(names_conn)] == [("Alpha", "Mid"), ("Fun", "Abe"), ("Fun", "Zed")]


def test_add_subcategory_appends_nothing_to_name_changes(names_conn):
    seed_names(names_conn)
    mongo.add_subcategory(names_conn, "Fun", "Spare")
    assert names_conn.db.subcategories.count_documents({}) == 1
    assert names_conn.db.name_changes.count_documents({}) == 0


def test_add_subcategory_to_an_unknown_category_is_no_such_category(names_conn):
    seed_names(names_conn)
    with pytest.raises(NoSuchName) as refusal:
        mongo.add_subcategory(names_conn, "Ghost", "Spare")
    assert refusal.value.kind == "category"


def test_add_subcategory_refuses_a_pair_that_is_declared(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Fun", "Spare")
    with pytest.raises(NameTaken):
        mongo.add_subcategory(names_conn, "Fun", "Spare")
    assert names_conn.db.subcategories.count_documents({}) == 1


def test_add_subcategory_refuses_a_pair_that_is_only_used(names_conn):
    seed_names(names_conn)
    before = snapshot(names_conn)
    with pytest.raises(NameTaken):
        mongo.add_subcategory(names_conn, "Groceries", "Cafe")
    assert snapshot(names_conn) == before


def test_add_subcategory_under_debts_is_refused_with_the_debt_people_text(names_conn):
    seed_names(names_conn)
    with pytest.raises(NamedInCode) as refusal:
        mongo.add_subcategory(names_conn, "Debts", "Bob")
    assert refusal.value.detail == "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE"
    assert names_conn.db.subcategories.count_documents({}) == 0


# rename_subcategory

def test_rename_subcategory_moves_a_declared_document(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Fun", "Spare")
    mongo.rename_subcategory(names_conn, "Fun", "Spare", "Extra")
    assert names_conn.db.subcategories.find_one({"_id": "Fun|Spare"}) is None
    doc = names_conn.db.subcategories.find_one({"_id": "Fun|Extra"})
    assert doc is not None
    assert (doc["category"], doc["name"], doc["created_at"]) == ("Fun", "Extra", _LONG_AGO)
    assert names_conn.db.subcategories.count_documents({}) == 1


def test_rename_subcategory_rewrites_the_pair_in_ledger_plan_rules_and_rulings(names_conn):
    seed_names(names_conn)
    mongo.rename_subcategory(names_conn, "Groceries", "Cafe", "Coffee")
    assert ledger_names(names_conn) == [("t1", "Groceries", "Coffee"), ("t2", "Fun", None)]
    assert sorted((p.id, p.subcategory) for p in mongo.load_plan_lines(names_conn)) == [
        ("2026-01|Fun||UAH", ""), ("2026-01|Groceries|Coffee|UAH", "Coffee"),
    ]
    inputs = store.load_inputs(names_conn, today=TODAY)
    assert [r.result["subcategory"] for r in inputs.rules] == ["Coffee"]
    assert [g.payload["subcategory"] for g in inputs.rulings] == ["Coffee"]
    assert [r.result["category"] for r in inputs.rules] == ["Groceries"]


def test_rename_subcategory_of_a_pair_that_is_only_used_creates_no_document(names_conn):
    seed_names(names_conn)
    mongo.rename_subcategory(names_conn, "Groceries", "Cafe", "Coffee")
    assert ledger_names(names_conn)[0] == ("t1", "Groceries", "Coffee")
    assert names_conn.db.subcategories.count_documents({}) == 0


def test_rename_subcategory_leaves_the_same_name_under_another_category_alone(names_conn):
    seed_names(names_conn)
    save(names_conn, (entry("t1", category="Groceries", subcategory="Cafe"), entry("t2", category="Fun", subcategory="Cafe")))
    mongo.rename_subcategory(names_conn, "Groceries", "Cafe", "Coffee")
    assert ledger_names(names_conn) == [("t1", "Groceries", "Coffee"), ("t2", "Fun", "Cafe")]


def test_rename_subcategory_appends_a_name_change(names_conn):
    seed_names(names_conn)
    mongo.rename_subcategory(names_conn, "Groceries", "Cafe", "Coffee")
    assert mongo.load_name_changes(names_conn) == (NameChange(1, "Groceries", "Cafe", "Groceries", "Coffee"),)
    doc = names_conn.db.name_changes.find_one({"_id": 1})
    assert (doc["category"], doc["subcategory"], doc["new_category"], doc["new_subcategory"]) == ("Groceries", "Cafe", "Groceries", "Coffee")


def test_rename_subcategory_to_a_declared_or_used_or_same_name_is_refused(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Groceries", "Bar")
    declare(names_conn, "Groceries", "Spare")
    for new in ("Bar", "Spare", "Cafe"):
        before = snapshot(names_conn)
        with pytest.raises(NameTaken):
            mongo.rename_subcategory(names_conn, "Groceries", "Spare" if new != "Spare" else "Bar", new)
        assert snapshot(names_conn) == before


def test_rename_subcategory_of_an_unknown_pair_is_no_such_subcategory(names_conn):
    seed_names(names_conn)
    with pytest.raises(NoSuchName) as refusal:
        mongo.rename_subcategory(names_conn, "Fun", "Ghost", "Spare")
    assert refusal.value.kind == "subcategory"


def test_rename_subcategory_of_an_unknown_category_is_no_such_category(names_conn):
    seed_names(names_conn)
    with pytest.raises(NoSuchName) as refusal:
        mongo.rename_subcategory(names_conn, "Ghost", "Cafe", "Coffee")
    assert refusal.value.kind == "category"


def test_rename_subcategory_under_debts_is_refused(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Debts", "Bob")
    before = snapshot(names_conn)
    with pytest.raises(NamedInCode) as refusal:
        mongo.rename_subcategory(names_conn, "Debts", "Bob", "Rob")
    assert refusal.value.detail == "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE"
    assert snapshot(names_conn) == before


# remove_subcategory

def test_remove_subcategory_deletes_an_unused_declared_one_and_appends_nothing(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Fun", "Spare")
    declare(names_conn, "Fun", "Keep")
    mongo.remove_subcategory(names_conn, "Fun", "Spare")
    assert [d["_id"] for d in names_conn.db.subcategories.find()] == ["Fun|Keep"]
    assert names_conn.db.name_changes.count_documents({}) == 0


def test_remove_subcategory_refuses_a_used_one_and_names_every_use(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Groceries", "Cafe")
    before = snapshot(names_conn)
    with pytest.raises(InUse) as refusal:
        mongo.remove_subcategory(names_conn, "Groceries", "Cafe")
    assert refusal.value.detail == "used by: 1 ledger rows, 1 plan lines, 1 rules, 1 rulings"
    assert snapshot(names_conn) == before


def test_remove_subcategory_of_an_unknown_pair_is_no_such_subcategory(names_conn):
    seed_names(names_conn)
    with pytest.raises(NoSuchName) as refusal:
        mongo.remove_subcategory(names_conn, "Fun", "Ghost")
    assert refusal.value.kind == "subcategory"


def test_remove_subcategory_of_an_unknown_category_is_no_such_category(names_conn):
    seed_names(names_conn)
    with pytest.raises(NoSuchName) as refusal:
        mongo.remove_subcategory(names_conn, "Ghost", "Cafe")
    assert refusal.value.kind == "category"


def test_remove_subcategory_under_debts_is_refused(names_conn):
    seed_names(names_conn)
    declare(names_conn, "Debts", "Bob")
    with pytest.raises(NamedInCode):
        mongo.remove_subcategory(names_conn, "Debts", "Bob")
    assert names_conn.db.subcategories.count_documents({}) == 1


# MF-40/T1: the subcategory that is an investment account's name is fixed

_FUND_FIXED = "Fund is an investment account, its name can't change here"


def _seed_investment(connection) -> None:
    seed_names(connection)
    for name in ("Investments", "Food"):
        connection.db.categories.insert_one({"_id": name, "name": name, "created_by": "import"})
    insert_row(connection, "accounts", {
        "id": "fund", "name": "Fund", "currency": "UAH", "owner": "o", "role": "investment", "include": False,
        "cash_from": None, "fx_income_floor_step": Decimal("1.00"), "cash_opening": None, "kind": "investment",
        "opening_balance": Decimal("0.00"), "note": None,
    })
    for category, name in (("Investments", "Fund"), ("Investments", "Other"), ("Food", "Fund")):
        declare(connection, category, name)


@pytest.mark.parametrize("edit", ["rename", "remove"])
def test_t1_the_subcategory_of_an_investment_account_is_named_in_code(names_conn, edit):
    _seed_investment(names_conn)
    before = snapshot(names_conn)
    with pytest.raises(NamedInCode) as refusal:
        if edit == "rename":
            mongo.rename_subcategory(names_conn, "Investments", "Fund", "Bonds")
        else:
            mongo.remove_subcategory(names_conn, "Investments", "Fund")
    assert refusal.value.detail == _FUND_FIXED
    assert snapshot(names_conn) == before


def test_t1_another_subcategory_cannot_take_the_name_of_an_investment_account(names_conn):
    _seed_investment(names_conn)
    names_conn.db.subcategories.delete_one({"_id": "Investments|Fund"})  # the account's own pair is not declared
    before = snapshot(names_conn)
    with pytest.raises(NameTaken):
        mongo.rename_subcategory(names_conn, "Investments", "Other", "Fund")
    assert snapshot(names_conn) == before


@pytest.mark.parametrize("category, old", [("Investments", "Other"), ("Food", "Fund")])
def test_t1_other_subcategories_still_rename_next_to_an_investment_account(names_conn, category, old):
    _seed_investment(names_conn)
    mongo.rename_subcategory(names_conn, category, old, "Bonds")
    assert names_conn.db.subcategories.find_one({"_id": f"{category}|Bonds"}) is not None
    assert names_conn.db.subcategories.find_one({"_id": f"{category}|{old}"}) is None


# R10: one transaction per write

def _failing(*args, **kwargs):
    raise RuntimeError("write failed after the first collection was changed")


def test_a_failure_in_rename_category_leaves_every_collection_as_it_was(names_conn, monkeypatch):
    seed_names(names_conn)
    declare(names_conn, "Groceries", "Spare")
    before = snapshot(names_conn)
    monkeypatch.setattr(mongo, "_move_name_rows", _failing, raising=False)
    with pytest.raises(RuntimeError):
        mongo.rename_category(names_conn, "Groceries", "Food")
    monkeypatch.undo()
    assert snapshot(names_conn) == before


def test_a_failure_in_rename_subcategory_leaves_every_collection_as_it_was(names_conn, monkeypatch):
    seed_names(names_conn)
    declare(names_conn, "Groceries", "Cafe")
    before = snapshot(names_conn)
    monkeypatch.setattr(mongo, "_move_name_rows", _failing, raising=False)
    with pytest.raises(RuntimeError):
        mongo.rename_subcategory(names_conn, "Groceries", "Cafe", "Coffee")
    monkeypatch.undo()
    assert snapshot(names_conn) == before


def test_a_failed_name_change_append_in_rename_category_rolls_the_rename_back(names_conn, monkeypatch):
    seed_names(names_conn)
    before = snapshot(names_conn)
    real_one, real_many = Collection.insert_one, Collection.insert_many

    def failing_one(self, doc, *args, **kwargs):
        if self.name == "name_changes":
            raise RuntimeError("append failed")
        return real_one(self, doc, *args, **kwargs)

    def failing_many(self, docs, *args, **kwargs):
        if self.name == "name_changes":
            raise RuntimeError("append failed")
        return real_many(self, docs, *args, **kwargs)

    monkeypatch.setattr(Collection, "insert_one", failing_one)
    monkeypatch.setattr(Collection, "insert_many", failing_many)
    with pytest.raises(RuntimeError):
        mongo.rename_category(names_conn, "Groceries", "Food")
    monkeypatch.undo()
    assert snapshot(names_conn) == before


def test_t1_debts_subcategory_guard_names_debt_accounts(names_conn):
    seed_names(names_conn)
    with pytest.raises(NamedInCode) as refusal:
        mongo.add_subcategory(names_conn, "Debts", "Bob")
    assert refusal.value.detail == "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE"


@pytest.mark.parametrize(("rename", "args", "moved_id"), [
    ("rename_category", ("Groceries", "Food"), "2026-01|Food|Cafe|UAH"),
    ("rename_subcategory", ("Groceries", "Cafe", "Coffee"), "2026-01|Groceries|Coffee|UAH"),
], ids=["category", "subcategory"])
def test_a_rename_keeps_the_due_day_of_a_plan_line(names_conn, rename, args, moved_id):
    seed_names(names_conn)
    names_conn.db.plan_lines.update_one({"_id": "2026-01|Groceries|Cafe|UAH"}, {"$set": {"due_day": 15}})
    getattr(mongo, rename)(names_conn, *args)
    assert names_conn.db.plan_lines.find_one({"_id": moved_id}).get("due_day") == 15


@pytest.mark.parametrize(("rename", "args", "moved_id"), [
    ("rename_category", ("Groceries", "Food"), "2026-01|Food|Cafe|UAH"),
    ("rename_subcategory", ("Groceries", "Cafe", "Coffee"), "2026-01|Groceries|Coffee|UAH"),
], ids=["category", "subcategory"])
def test_a_rename_keeps_the_closed_mark_of_a_plan_line(names_conn, rename, args, moved_id):
    seed_names(names_conn)
    names_conn.db.plan_lines.update_one({"_id": "2026-01|Groceries|Cafe|UAH"}, {"$set": {"closed": True}})
    getattr(mongo, rename)(names_conn, *args)
    assert names_conn.db.plan_lines.find_one({"_id": moved_id}).get("closed") is True


@pytest.mark.parametrize(("rename", "args", "moved_id"), [
    ("rename_category", ("Groceries", "Food"), "2026-01|Food|Cafe|UAH"),
    ("rename_subcategory", ("Groceries", "Cafe", "Coffee"), "2026-01|Groceries|Coffee|UAH"),
], ids=["category", "subcategory"])
def test_a_rename_keeps_the_payout_flag_of_a_plan_line(names_conn, rename, args, moved_id):
    seed_names(names_conn)
    names_conn.db.plan_lines.update_one({"_id": "2026-01|Groceries|Cafe|UAH"}, {"$set": {"due_prev_month": True}})
    getattr(mongo, rename)(names_conn, *args)
    assert names_conn.db.plan_lines.find_one({"_id": moved_id}).get("due_prev_month") is True
