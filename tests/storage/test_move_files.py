"""The one-off move of the account fields from the files to the store. Synthetic data only."""

import dataclasses
from datetime import UTC, date, datetime, timedelta

import pytest

from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.core._builders import account, debt_account, owner
from tests.services.test_change import TODAY, dump, seed

FIELDS = {
    "a-always": ("always", "TOKEN_A"),
    "b-demand": ("on-demand", "TOKEN_B"),
    "c-never": ("never", "TOKEN_C"),
    "d-manual": ("never", None),
}
MOVED = FIELDS | {"e-debt": ("never", None)}


def _import(conn) -> None:
    store.replace_imported(
        conn, owners=(owner(),),
        accounts=(
            account("a-always"), account("b-demand"), account("c-never"),
            account("d-manual", kind="cash", cash_from=date(2026, 1, 1)), debt_account("e-debt", "Eve", "5.00"),
        ),
        transactions=(), rules=(), rulings=(), categories=("Debts",), fx_rates=(), category_colours={},
    )


@pytest.fixture
def accounts(store_conn):
    _import(store_conn)
    return store_conn


def _raw(conn) -> dict:
    return {d["_id"]: (d.get("pull"), d.get("token_env")) for d in conn.db.accounts.find()}


def _mark(conn):
    return conn.db.build_state.find_one({"_id": "inputs"})


def test_every_stored_account_gets_its_fields(accounts):
    assert store.move_files(accounts, FIELDS) == 5
    assert _raw(accounts) == MOVED


@pytest.mark.parametrize("load", [
    lambda c: store.load_inputs(c, today=TODAY).accounts, store.stored_accounts,
], ids=["load_inputs", "stored_accounts"])
def test_the_fields_come_back(accounts, load):
    store.move_files(accounts, FIELDS)
    assert {a.id: (a.pull, a.token_env) for a in load(accounts)} == MOVED


def test_an_account_with_no_stored_fields_reads_as_never(accounts):
    for loaded in (store.load_inputs(accounts, today=TODAY).accounts, store.stored_accounts(accounts)):
        assert {(a.pull, a.token_env) for a in loaded} == {("never", None)}


def test_the_mark_is_absent_before_and_a_utc_time_after(accounts):
    assert store.files_moved_at(accounts) is None
    store.move_files(accounts, FIELDS)
    moved_at = store.files_moved_at(accounts)
    assert isinstance(moved_at, datetime)
    assert abs(datetime.now(UTC).replace(tzinfo=None) - moved_at) < timedelta(minutes=1)
    assert _mark(accounts)["files_moved_at"] == moved_at


def test_a_second_move_is_refused_and_writes_nothing(accounts):
    store.move_files(accounts, FIELDS)
    before = dump(accounts)
    with pytest.raises(store.FilesMoved):
        store.move_files(accounts, {"a-always": ("never", None)})
    assert dump(accounts) == before


def test_an_unknown_account_id_is_refused_and_writes_nothing(accounts):
    before = dump(accounts)
    with pytest.raises(store.AccountRefused, match="ghost"):
        store.move_files(accounts, FIELDS | {"ghost": ("never", None)})
    assert dump(accounts) == before
    assert _mark(accounts) is None


@pytest.mark.parametrize(("fields", "constraint"), [
    (("sometimes", "TOKEN_A"), "accounts_pull_check"),
    (("never", "  "), "accounts_token_env_check"),
    (("always", None), "accounts_token_env_check"),
    (("on-demand", None), "accounts_token_env_check"),
], ids=["bad-pull", "blank-token", "always-no-token", "on-demand-no-token"])
def test_a_bad_field_is_refused_by_the_check(accounts, fields, constraint):
    before = dump(accounts)
    with pytest.raises(StoreRefused) as refusal:
        store.move_files(accounts, FIELDS | {"a-always": fields})
    assert refusal.value.constraint == constraint
    assert dump(accounts) == before


def test_an_import_after_the_move_leaves_the_fields(accounts):
    store.move_files(accounts, FIELDS)
    accounts.db.build_state.delete_one({"_id": "inputs"})
    _import(accounts)
    assert _raw(accounts) == MOVED


def test_the_move_leaves_the_ledger_and_the_summaries(store_conn):
    seed(store_conn)
    before = dump(store_conn, "ledger_entries", "month_summaries")
    assert before["ledger_entries"] and before["month_summaries"]
    store.move_files(store_conn, {"acc1": ("always", "TOKEN_A")})
    assert dump(store_conn, "ledger_entries", "month_summaries") == before


def test_an_import_that_changes_an_account_leaves_its_fields(accounts):
    store.move_files(accounts, FIELDS)
    accounts.db.build_state.delete_one({"_id": "inputs"})
    accounts.db.accounts.update_one({"_id": "a-always"}, {"$set": {"name": "old name"}})
    _import(accounts)
    assert accounts.db.accounts.find_one({"_id": "a-always"})["name"] == "a-always"
    assert _raw(accounts) == MOVED


def test_an_import_gives_a_new_account_its_fields_and_leaves_a_stored_one(store_conn):
    def load(*accounts):
        store.replace_imported(store_conn, owners=(owner(),), accounts=accounts, transactions=(), rules=(), rulings=(),
                               categories=(), fx_rates=(), category_colours={})

    stored = dataclasses.replace(account("a"), pull="always", token_env="TOKEN_A")
    load(stored)
    load(dataclasses.replace(stored, pull="never", token_env="OTHER"), dataclasses.replace(stored, id="b", name="b"))
    assert _raw(store_conn) == {"a": ("always", "TOKEN_A"), "b": ("always", "TOKEN_A")}
