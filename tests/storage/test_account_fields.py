"""The pull fields of a stored account: read back, and left alone by replace_imported. Synthetic data only."""

import dataclasses
from datetime import date

import pytest

from moneyflow.storage import store
from tests.core._builders import account, debt_account, owner
from tests.services.test_change import TODAY

FIELDS = {
    "a-always": ("always", "TOKEN_A"),
    "b-demand": ("on-demand", "TOKEN_B"),
    "c-never": ("never", "TOKEN_C"),
    "d-manual": ("never", None),
    "e-debt": ("never", None),
}
# an account with the defaults is stored with no pull fields
STORED = FIELDS | {"d-manual": (None, None), "e-debt": (None, None)}
ACCOUNTS = (
    account("a-always"), account("b-demand"), account("c-never"),
    account("d-manual", kind="cash", cash_from=date(2026, 1, 1)), debt_account("e-debt", "Eve", "5.00"),
)


def _load(conn, accounts) -> None:
    store.replace_imported(
        conn, owners=(owner(),), accounts=accounts, transactions=(), rules=(), rulings=(), categories=("Debts",),
        fx_rates=(), category_colours={})


def _with_fields():
    return tuple(dataclasses.replace(a, pull=FIELDS[a.id][0], token_env=FIELDS[a.id][1]) for a in ACCOUNTS)


def _raw(conn) -> dict:
    return {d["_id"]: (d.get("pull"), d.get("token_env")) for d in conn.db.accounts.find()}


@pytest.mark.parametrize("load", [
    lambda c: store.load_inputs(c, today=TODAY).accounts, store.stored_accounts,
], ids=["load_inputs", "stored_accounts"])
def test_the_fields_come_back(store_conn, load):
    _load(store_conn, _with_fields())
    assert {a.id: (a.pull, a.token_env) for a in load(store_conn)} == FIELDS


def test_an_account_with_no_stored_fields_reads_as_never(store_conn):
    _load(store_conn, ACCOUNTS)
    store_conn.db.accounts.update_many({}, {"$unset": {"pull": "", "token_env": ""}})
    for loaded in (store.load_inputs(store_conn, today=TODAY).accounts, store.stored_accounts(store_conn)):
        assert {(a.pull, a.token_env) for a in loaded} == {("never", None)}


def test_an_import_leaves_the_fields(store_conn):
    _load(store_conn, _with_fields())
    _load(store_conn, ACCOUNTS)
    assert _raw(store_conn) == STORED


def test_an_import_that_changes_an_account_leaves_its_fields(store_conn):
    _load(store_conn, _with_fields())
    store_conn.db.accounts.update_one({"_id": "a-always"}, {"$set": {"name": "old name"}})
    _load(store_conn, ACCOUNTS)
    assert store_conn.db.accounts.find_one({"_id": "a-always"})["name"] == "a-always"
    assert _raw(store_conn) == STORED


def test_an_import_gives_a_new_account_its_fields_and_leaves_a_stored_one(store_conn):
    stored = dataclasses.replace(account("a"), pull="always", token_env="TOKEN_A")
    _load(store_conn, (stored,))
    _load(store_conn, (dataclasses.replace(stored, pull="never", token_env="OTHER"),
                       dataclasses.replace(stored, id="b", name="b")))
    assert _raw(store_conn) == {"a": ("always", "TOKEN_A"), "b": ("always", "TOKEN_A")}
