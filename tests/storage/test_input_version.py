"""Every write of a build input moves the version, so a save built on older inputs fails."""

import ast
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError, OperationFailure

from moneyflow.core.names import NameTaken
from moneyflow.storage import mongo, store
from tests.conftest import is_firestore
from tests.in_transaction import in_transaction
from tests.core._builders import account, owner, tx
from tests.storage.test_mongo_ledger import declare, seed_names
from tests.storage.test_transfers import make, seed
from tests.store_rows import insert_row
from tests.tools.test_accounts_kind import _unmoved
from tests.tools.test_investment_account import _plant


def _set_version(conn, version: int) -> None:
    conn.db.build_state.replace_one({"_id": "ledger"}, {"version": version}, upsert=True)


def _names(conn, collection: str) -> set[str]:
    return {d["_id"] for d in conn.db[collection].find()}


def _override(conn) -> None:
    insert_row(conn, "rulings", {
        "id": "override:t2", "transaction_id": "t2", "kind": "category",
        "payload": {"category": "Fun", "subcategory": None, "note": None},
        "created_by": "import", "created_at": datetime(2026, 1, 1),
    })


def _import(conn) -> None:
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1"), tx("t2"), tx("t3")), rules=(),
        rulings=(), categories=("Groceries", "Fun", "Alpha", "Credit", "Debts"), fx_rates=(), category_colours={},
    )


def _invest(opening: str):
    def act(conn) -> None:
        store.set_investment_account(conn, id="fund", name="Fund", opening=Decimal(opening), note=None)

    return act


def _opening(conn) -> Decimal | None:
    doc = conn.db.accounts.find_one({"_id": "fund"})
    return doc and doc["opening_balance"].to_decimal()


# writer -> (what to plant, the write, did it land)
_WRITERS = {
    "replace_imported": (seed_names, _import, lambda c: "t3" in _names(c, "transactions")),
    "add_category": (seed_names, lambda c: store.add_category(c, "New"), lambda c: "New" in _names(c, "categories")),
    "rename_category": (
        seed_names, lambda c: store.rename_category(c, "Alpha", "Beta"),
        lambda c: {"Alpha", "Beta"} & _names(c, "categories") == {"Beta"},
    ),
    "remove_category": (
        seed_names, lambda c: store.remove_category(c, "Alpha"), lambda c: "Alpha" not in _names(c, "categories"),
    ),
    "add_subcategory": (
        seed_names, lambda c: store.add_subcategory(c, "Fun", "Games"),
        lambda c: "Fun|Games" in _names(c, "subcategories"),
    ),
    "rename_subcategory": (
        seed_names, lambda c: store.rename_subcategory(c, "Groceries", "Cafe", "Coffee"),
        lambda c: c.db.ledger_entries.count_documents({"subcategory": "Coffee"}) == 1,
    ),
    "remove_subcategory": (
        lambda c: (seed_names(c), declare(c, "Fun", "Games")),
        lambda c: store.remove_subcategory(c, "Fun", "Games"),
        lambda c: "Fun|Games" not in _names(c, "subcategories"),
    ),
    "adopt_imported_overrides": (
        lambda c: (seed_names(c), _override(c)), store.adopt_imported_overrides,
        lambda c: c.db.rulings.find_one({"_id": "override:t2"})["created_by"] == "operator",
    ),
    "set_investment_account creates": (seed_names, _invest("12.50"), lambda c: _opening(c) == Decimal("12.50")),
    "set_investment_account changes": (
        lambda c: (seed_names(c), _plant(c)), _invest("200.00"), lambda c: _opening(c) == Decimal("200.00"),
    ),
    "move_people_to_accounts": (
        _unmoved, store.move_people_to_accounts,
        lambda c: {"alice", "bob"} <= _names(c, "accounts") and not _names(c, "people"),
    ),
}


@pytest.mark.parametrize("writer", _WRITERS)
def test_each_input_writer_moves_the_version(mongo_conn, writer):
    plant, act, landed = _WRITERS[writer]
    plant(mongo_conn)
    _set_version(mongo_conn, 7)
    act(mongo_conn)
    assert landed(mongo_conn), f"{writer} did not write"
    assert store.load_version(mongo_conn) == 8, f"{writer} did not move the version by one"


def test_the_first_input_write_makes_the_version(mongo_conn):
    store.add_category(mongo_conn, "New")
    assert store.load_version(mongo_conn) == 1


def test_a_refused_writer_leaves_the_version(mongo_conn):
    seed_names(mongo_conn)
    _set_version(mongo_conn, 7)
    with pytest.raises(NameTaken):
        store.add_category(mongo_conn, "Fun")
    assert store.load_version(mongo_conn) == 7


def test_plan_and_colour_edits_leave_the_version(mongo_conn):
    seed_names(mongo_conn)
    _set_version(mongo_conn, 7)
    store.set_plan_amount(mongo_conn, "2026-01", "Fun", "", "UAH", Decimal("6.00"))
    store.set_due_day(mongo_conn, "2026-01", "Fun", "", 3, False)
    store.set_line_closed(mongo_conn, "2026-01", "Fun", "", True)
    store.set_category_colour(mongo_conn, "Fun", "#e8a87c")
    assert store.load_version(mongo_conn) == 7


def test_a_name_edit_retries_a_write_conflict(mongo_conn, monkeypatch):
    seed_names(mongo_conn)
    _set_version(mongo_conn, 7)
    tries: list[str] = []
    real = Collection.insert_one

    def conflicting_once(self, doc, *args, **kwargs):
        if self.name == "categories":
            tries.append(doc["_id"])
            if len(tries) == 1:
                raise OperationFailure("write conflict", 112, {"errorLabels": ["TransientTransactionError"]})
        return real(self, doc, *args, **kwargs)

    monkeypatch.setattr(Collection, "insert_one", conflicting_once)
    try:
        store.add_category(mongo_conn, "New")
    except OperationFailure as error:
        pytest.fail(f"the write conflict was not retried: {error}")
    assert len(tries) == 2
    assert mongo_conn.db.categories.count_documents({"_id": "New"}) == 1
    assert store.load_version(mongo_conn) == 8


def test_a_repeated_transfer_id_is_refused_by_the_id_key(store_conn, store_url):
    seed(store_conn, build=False)
    in_transaction(store_conn, store.insert_transfer, make("t1"))
    first = list(store_conn.db.transfers.find())
    # MongoDB names the index, Firestore names the key of the document
    refusal = r'E11000.*"_id": "t1"' if is_firestore(store_url) else "_id_"
    with pytest.raises(DuplicateKeyError, match=refusal):
        in_transaction(store_conn, store.insert_transfer, make("t1", amount=Decimal("5.00")))
    assert [d["_id"] for d in first] == ["t1"]
    assert list(store_conn.db.transfers.find()) == first


_WRITES = frozenset({
    "insert_one", "insert_many", "replace_one", "update_one", "update_many", "delete_one", "delete_many", "bulk_write",
    "find_one_and_update", "find_one_and_replace", "find_one_and_delete",
})
MOVES_THE_VERSION = {
    "replace_imported", "add_category", "rename_category", "remove_category", "add_subcategory", "rename_subcategory",
    "remove_subcategory", "adopt_imported_overrides", "set_investment_account", "move_people_to_accounts",
}
INSIDE_A_CALLERS_TRANSACTION = {
    "set_category_ruling", "clear_category_ruling", "insert_transfer", "delete_transfer", "insert_cash_edit",
    "delete_cash_edit", "_insert_input", "_append_ruling_change", "_append_change", "_move_name_rows",
    "_move_name_cells",
    "_insert_investment_account", "_write_outcome",
    "replace_documents", "append_entry_change", "_record", "_delete_input", "set_not_counted", "clear_not_counted",
    "set_salary_month", "clear_salary_month",
}
NOT_A_BUILD_INPUT = {
    "save", "_move_version", "_write_difference", "save_balances", "set_category_colour", "set_plan_amount",
    "set_due_day", "set_line_closed", "take_bank_load", "step_bank_load",
    "start_bank_load", "refuse_bank_start", "take_from_held",
}


def _called(function: ast.FunctionDef) -> tuple[set[str], set[str]]:
    """The plain names and the method names called anywhere inside, nested functions included."""
    calls = [node.func for node in ast.walk(function) if isinstance(node, ast.Call)]
    return (
        {f.id for f in calls if isinstance(f, ast.Name)},
        {f.attr for f in calls if isinstance(f, ast.Attribute)},
    )


def _writers(functions: dict[str, ast.FunctionDef]) -> set[str]:
    """The functions that write, directly or through a function of the same module."""
    found = {"_write_input"} | {name for name, f in functions.items() if _called(f)[1] & _WRITES}
    while True:
        more = {name for name, f in functions.items() if _called(f)[0] & found} - found
        if not more:
            return found - {"_write_input"}
        found |= more


def test_every_function_that_writes_an_input_is_known():
    tree = ast.parse(Path(mongo.__file__).read_text())
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    writers = _writers(functions)
    known = MOVES_THE_VERSION | INSIDE_A_CALLERS_TRANSACTION | NOT_A_BUILD_INPUT
    assert sorted(writers - known) == [], "a new function writes: put it in one of the three sets of this test"
    assert sorted(known - writers) == [], "named in one of the three sets of this test, but does not write"
    around = sorted(n for n in MOVES_THE_VERSION if "_write_input" not in _called(functions[n])[0])
    assert around == [], "writes a build input without _write_input, so the version does not move"
